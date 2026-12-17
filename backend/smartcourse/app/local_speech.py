"""Keep the original voice model on CPU when the allocated GPU cannot hold it."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

from .speech_worker import exchange


def needs_cpu_speech():
    mode = os.environ.get('SMARTCOURSE_COSYVOICE_EXECUTION', 'auto')
    if mode not in {'auto', 'cpu_process', 'in_process'}:
        raise ValueError('未知的 CosyVoice 执行方式。')
    if mode != 'auto':
        return mode == 'cpu_process'
    try:
        import torch
    except ImportError:
        return False
    if not torch.cuda.is_available():
        return False
    free, _total = torch.cuda.mem_get_info()
    return free < 4096 * 1024 * 1024


class LocalSpeechSession:
    """One owned worker, original weights and precision, private persistent socket."""
    def __init__(self, reference):
        self.reference = Path(reference).resolve()
        self.reference_bytes = self.reference.read_bytes()
        root = Path(os.environ['SMARTCOURSE_ROOT']).resolve()
        self.root = root/'speech-sessions'/uuid.uuid4().hex[:12]
        self.socket = self.root/'worker.sock'
        self.process = None

    def start(self):
        self.root.mkdir(parents=True, exist_ok=False)
        (self.root/'reference.wav').write_bytes(self.reference_bytes)
        package = Path(__file__).resolve().parents[1]
        env = os.environ.copy()
        env.update(CUDA_VISIBLE_DEVICES='', SMARTCOURSE_COSYVOICE_EXECUTION='in_process',
                   SMARTCOURSE_SESSION_TMP=str(self.root/'tmp'),
                   PYTHONPATH=os.pathsep.join([str(package), str(package/'agents'), env.get('PYTHONPATH', '')]),
                   PYTHONDONTWRITEBYTECODE='1')
        threads = os.environ.get('SMARTCOURSE_COSYVOICE_CPU_THREADS', '8')
        env.update(OMP_NUM_THREADS=threads, MKL_NUM_THREADS=threads, OPENBLAS_NUM_THREADS=threads)
        policy = {'device': 'cpu', 'model': env['SMARTCOURSE_COSYVOICE_MODEL'],
                  'reference': str(self.reference), 'precision': 'original_model_default',
                  'courseAcceptance': 'pending_actual_speech_and_final_media_checks'}
        (self.root/'execution.json').write_text(json.dumps(policy, ensure_ascii=False, indent=2))
        with (self.root/'worker.log').open('ab') as log:
            self.process = subprocess.Popen([sys.executable, '-B', '-m', 'app.speech_worker',
                '--serve', str(self.root)], cwd=self.root, env=env, stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT)
        for _ in range(300):
            if self.socket.exists():
                return
            if self.process.poll() is not None:
                raise RuntimeError('原模型 CPU 配音进程启动失败，请检查持久化日志：'+str(self.root/'worker.log'))
            time.sleep(.2)
        raise RuntimeError('原模型 CPU 配音进程未及时建立会话。')

    def synthesize(self, text, output, language):
        if self.reference.read_bytes() != self.reference_bytes:
            raise ValueError('参考声音在执行期间发生变化。')
        if self.process is None:
            self.start()
        result = exchange(self.socket, {'id': uuid.uuid4().hex, 'text': text, 'language': language}, timeout=3600)
        if not result.get('ok'):
            raise RuntimeError('原模型 CPU 配音失败：'+result.get('error', '未知错误'))
        source = Path(result['output']).resolve()
        if not source.is_relative_to(self.root.resolve()):
            raise ValueError('配音输出超出当前会话目录。')
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, output)
        shutil.copy2(source.with_suffix('.timing.json'), output.with_suffix('.timing.json'))
        output.with_suffix('.execution.json').write_text(json.dumps({
            'workerPid': self.process.pid, 'session': str(self.root), 'device': 'cpu',
            'model': os.environ['SMARTCOURSE_COSYVOICE_MODEL'],
            'originalModelAndPrecisionPreserved': True}, ensure_ascii=False, indent=2))
        return result['duration']

    def close(self):
        if self.process is None:
            return
        if self.process.poll() is None:
            exchange(self.socket, {'action': 'close'}, timeout=20)
            self.process.wait(timeout=30)
        self.process = None
