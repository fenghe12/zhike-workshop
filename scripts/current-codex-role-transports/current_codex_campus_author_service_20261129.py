"""Campus-persistent transport for actual answers authored by the current Codex agent."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import base64
import json
import os
import select
import socket
import threading
import time

from app.config import configured_persistent_storage_root

# These are explicit file transports for actual current agents; no model runs here.
project_root=Path(os.environ['SMARTCOURSE_ROOT']).expanduser().resolve()
if not project_root.is_dir()or not project_root.is_relative_to(configured_persistent_storage_root()):
    raise RuntimeError('SMARTCOURSE_ROOT must exist under the explicitly configured persistent root.')
ROOT=project_root/'reports/supervision-20261129'
QUEUE=ROOT/'current-codex-author-queue'
MODEL='codex-host-agent'
AUTHOR='/root/formal_deeppresenter_execution'
LOCK=threading.Lock()

class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.0'
    def send_json(self,value,status=200):
        data=json.dumps(value,ensure_ascii=False).encode()
        self.send_response(status);self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    def do_GET(self):
        if self.path.rstrip('/').endswith('/models'):
            return self.send_json({'object':'list','data':[{'id':MODEL,'object':'model','owned_by':'actual-current-Codex-author-agent'}]})
        self.send_json({'status':'ok','actualProvider':'current active Codex host agent','actualAuthorAgent':AUTHOR,'queue':str(QUEUE),'automaticAnswers':False})
    def do_POST(self):
        request=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if request.get('model')!=MODEL or request.get('stream'):
            return self.send_json({'error':'This explicit transport accepts actual nonstreaming codex-host-agent requests only.'},400)
        with LOCK:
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
                if not url.startswith('data:'):normalized.append(part);continue
                kind,data=url.split(',',1)
                suffix='.png'if'image/png'in kind else'.jpg'
                image=folder/f'actual-image-{len(images)+1:02d}{suffix}'
                image.write_bytes(base64.b64decode(data));images.append(str(image))
                normalized.append({'type':'actual_local_image','path':str(image)})
            messages.append({**message,'content':normalized})
        record={'requestNumber':number,'status':'waiting_for_actual_current_codex_author_answer',
            'requestedModel':MODEL,'actualProvider':'current active Codex host agent','actualAuthorAgent':AUTHOR,
            'messages':messages,'tools':request.get('tools'),'responseFormat':request.get('response_format'),
            'actualImagePaths':images,'rawRequest':str(folder/'raw-request.json'),
            'answerFile':str(folder/'author-answer.json'),'createdUnixTime':time.time()}
        def save():
            (folder/'author-request.json').write_text(json.dumps(record,ensure_ascii=False,indent=2))
        save();answer_file=folder/'author-answer.json'
        while not answer_file.exists():
            readable,_,_=select.select([self.connection],[],[],0)
            if readable and not self.connection.recv(1,socket.MSG_PEEK):
                record.update(status='caller_disconnected_before_actual_author_answer');save();return
            time.sleep(.2)
        answer=json.loads(answer_file.read_text())
        if answer.get('actualAuthorAgent')!=AUTHOR or answer.get('actualProvider')!='current active Codex host agent' or not isinstance(answer.get('message'),dict):
            record.update(status='invalid_actual_author_identity_or_message');save()
            return self.send_json({'error':'Actual current author identity and message are mandatory.'},500)
        message=answer['message']
        if message.get('role')!='assistant':
            record.update(status='invalid_actual_author_role');save();return self.send_json({'error':'Actual author message role must be assistant.'},500)
        response={'id':f'actual-campus-codex-author-{number:04d}','object':'chat.completion','created':int(time.time()),'model':MODEL,
            'choices':[{'index':0,'message':message,'finish_reason':'tool_calls'if message.get('tool_calls')else'stop'}],
            'generation_provenance':{'actualProvider':'current active Codex host agent','actualAuthorAgent':AUTHOR,
                'actualRequestNumber':number,'source':'Actual Codex-authored message serialized by campus transport.','externalApiProviderClaim':False}}
        (folder/'actual-response.json').write_text(json.dumps(response,ensure_ascii=False,indent=2))
        record.update(status='actual_current_codex_author_answer_returned',completedUnixTime=time.time());save()
        try:self.send_json(response)
        except(BrokenPipeError,ConnectionResetError):record.update(status='actual_answer_preserved_caller_disconnected');save()
    def log_message(self,*args):pass

def main():
    ROOT.mkdir(parents=True,exist_ok=True)
    QUEUE.mkdir(exist_ok=True)
    server=ThreadingHTTPServer(('127.0.0.1',17816),Handler)
    (ROOT/'current-codex-campus-author-service.json').write_text(json.dumps({'pid':os.getpid(),'url':'http://127.0.0.1:17816',
        'model':MODEL,'actualAuthorAgent':AUTHOR,'queue':str(QUEUE),'automaticAnswers':False,
        'priorLocalHostTransportHistory':'retained; not falsely relabeled as campus calls'},ensure_ascii=False,indent=2))
    print('ACTUAL_CAMPUS_CODEX_AUTHOR_TRANSPORT_READY',flush=True)
    server.serve_forever()


if __name__=='__main__':main()
