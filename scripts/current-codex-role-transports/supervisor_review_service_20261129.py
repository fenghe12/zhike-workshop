"""Actual independent supervisor request/answer transport; no review is generated here."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import base64
import json
import os
import select
import socket
import shutil
import threading
import time

from app.config import configured_persistent_storage_root

# These are explicit file transports for actual current agents; no model runs here.
project_root=Path(os.environ['SMARTCOURSE_ROOT']).expanduser().resolve()
if not project_root.is_dir()or not project_root.is_relative_to(configured_persistent_storage_root()):
    raise RuntimeError('SMARTCOURSE_ROOT must exist under the explicitly configured persistent root.')
ROOT=project_root/'reports/supervision-20261129'
QUEUE=ROOT/'independent-supervisor-review-queue'
LOCK=threading.Lock()
MODEL='codex-independent-supervisor'
DELEGATE='/root/codex_ppt_slide_01'

def assigned_reviewer(request):
    import re
    schema=(request.get('response_format')or{}).get('schema',{})
    properties=schema.get('properties',{})
    text=chr(10).join(str(m.get('content',''))for m in request.get('messages',[]))
    is_math=any(key in properties for key in('frames','frameAssessments','reviewedFrames','frameReviews','frameIds'))
    if is_math or 'root-reviewed-math/'in text or 'MATHEMATICAL_KEYFRAME_ACTUAL_AUTHOR_01'in text:
        return '/root','generated-math-or-keyframe-review-independent-from-01-author'
    if 'checkedCriteria'in properties and 'mathematicalChecks'in properties:
        return '/root','whole-lecture-outline-or-macro-case-review'
    if 'serif-U07-representative/'in text:
        return DELEGATE,'static-serif-typography-authored-by-formal-execution-or-agent03'
    schema_text=json.dumps(schema,ensure_ascii=False)
    is_text=(all(key in properties for key in('reviewedUnitId','assessments'))or
             all(key in properties for key in('reviewedClaimIds','reviewedSentenceIds','objectAssessments')))
    if is_text and re.search(r'L0[2-8]-',schema_text):
        return DELEGATE,'L02-L08-actual-text-or-annotations-authored-by-formal-execution'
    return '/root','other-independent-scopes-including-final-mathematical-media'

class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.0'
    def send_json(self,value,status=200):
        data=json.dumps(value,ensure_ascii=False).encode()
        self.send_response(status);self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    def do_GET(self):
        if self.path.rstrip('/').endswith('/models'):
            return self.send_json({'object':'list','data':[{'id':MODEL,'object':'model','owned_by':'actual-current-Codex-supervisor-/root'}]})
        self.send_json({'status':'ok','actualProvider':'actual current Codex independent reviewers','reviewerAgents':['/root',DELEGATE],'queue':str(QUEUE),'automaticReviewAnswers':False})
    def do_POST(self):
        request=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if request.get('model')!=MODEL:
            return self.send_json({'error':'Independent review endpoint expects the actual codex-independent-supervisor identifier.'},400)
        with LOCK:
            folder=None
            for prior in sorted(QUEUE.glob('request-*')):
                state_file=prior/'review-request.json'
                if not state_file.is_file():continue
                state=json.loads(state_file.read_text())
                if state['status']=='transport_interrupted_before_review'and not(prior/'supervisor-answer.json').exists()and json.loads((prior/'raw-request.json').read_text())==request:
                    folder=prior;number=state['requestNumber']
                    backup=prior/'review-request-before-delegation.json'
                    if not backup.exists():shutil.copy2(state_file,backup)
                    break
            if folder is None:
                number=1
                while(QUEUE/f'request-{number:04d}').exists():number+=1
                folder=QUEUE/f'request-{number:04d}';folder.mkdir()
        (folder/'raw-request.json').write_text(json.dumps(request,ensure_ascii=False,indent=2))
        messages=[];images=[]
        for message in request.get('messages',[]):
            content=message.get('content')
            if not isinstance(content,list):messages.append(message);continue
            normalized=[]
            for part in content:
                if part.get('type')!='image_url':normalized.append(part);continue
                url=part['image_url']['url']
                if not url.startswith('data:'):
                    normalized.append(part);continue
                kind,data=url.split(',',1)
                suffix='.png'if'image/png'in kind else'.jpg'
                image=folder/f'actual-image-{len(images)+1:02d}{suffix}'
                image.write_bytes(base64.b64decode(data));images.append(str(image))
                normalized.append({'type':'actual_local_image','path':str(image),'originalEncoding':kind})
            messages.append({**message,'content':normalized})
        reviewer,scope=assigned_reviewer(request)
        provider='current Codex supervisor'if reviewer=='/root'else'current Codex independent reviewer'
        record={'requestNumber':number,'endpoint':self.path,'requestedModel':MODEL,
            'actualReviewerAgent':reviewer,'assignedReviewerAgent':reviewer,'actualProvider':provider,'assignedScope':scope,
            'assignmentSource':'Latest explicit supervisor delegation: 01 reviews actual L02-L08 text/annotations and other-author static typography; whole outlines and 01-authored mathematical media stay with /root.',
            'status':'waiting_for_actual_independent_supervisor_answer',
            'messages':messages,'actualImagePaths':images,'responseFormat':request.get('response_format'),
            'requestOptions':{k:v for k,v in request.items()if k not in{'messages','model'}},
            'rawRequest':str(folder/'raw-request.json'),'createdUnixTime':time.time(),
            'answerFile':str(folder/'supervisor-answer.json'),
            'answerContract':{'actualReviewerAgent':reviewer,'actualProvider':provider,'review':'Actual structured review after independently reading the complete request and opening actual images.'}}
        def write_record():
            (folder/'review-request.json').write_text(json.dumps(record,ensure_ascii=False,indent=2))
        write_record()
        answer_file=folder/'supervisor-answer.json'
        while not answer_file.exists():
            readable,_,_=select.select([self.connection],[],[],0)
            if readable and not self.connection.recv(1,socket.MSG_PEEK):
                record.update(status='caller_disconnected_before_independent_answer',endedUnixTime=time.time());write_record();return
            time.sleep(.2)
        answer=json.loads(answer_file.read_text())
        if answer.get('actualReviewerAgent')!=reviewer or answer.get('actualProvider')!=provider or not isinstance(answer.get('review'),dict):
            record.update(status='invalid_supervisor_answer_identity_or_structure');write_record()
            return self.send_json({'error':'Actual independent supervisor identity and structured review are mandatory.'},500)
        response={'id':f'actual-supervisor-review-{number:04d}','object':'chat.completion','created':int(time.time()),'model':MODEL,
            'choices':[{'index':0,'message':{'role':'assistant','content':json.dumps(answer['review'],ensure_ascii=False)},'finish_reason':'stop'}],
            'generation_provenance':{'actualProvider':provider,'actualReviewerAgent':reviewer,'actualRequestNumber':number,'source':'Actual independent reviewer-authored judgment, serialized by local transport.','externalApiProviderClaim':False}}
        (folder/'actual-response.json').write_text(json.dumps(response,ensure_ascii=False,indent=2))
        record.update(status='actual_independent_supervisor_answer_returned',completedUnixTime=time.time());write_record()
        try:self.send_json(response)
        except(BrokenPipeError,ConnectionResetError):
            record.update(status='actual_answer_preserved_caller_disconnected');write_record()
    def log_message(self,*args):pass

def main():
    ROOT.mkdir(parents=True,exist_ok=True)
    QUEUE.mkdir(exist_ok=True)
    server=ThreadingHTTPServer(('127.0.0.1',17817),Handler)
    (ROOT/'independent-supervisor-review-service.json').write_text(json.dumps({'pid':os.getpid(),'url':'http://127.0.0.1:17817','model':MODEL,'actualReviewerAgent':'/root','queue':str(QUEUE),'automaticAnswers':False},ensure_ascii=False,indent=2))
    print('ACTUAL_INDEPENDENT_SUPERVISOR_TRANSPORT_READY',flush=True)
    server.serve_forever()


if __name__=='__main__':main()
