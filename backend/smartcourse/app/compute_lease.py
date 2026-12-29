"""Synchronize a verified platform lease with the application's resource guard."""
import argparse
import json
import os
from pathlib import Path
from contextlib import contextmanager
import fcntl
import gc
import time
import sys


@contextmanager
def pronunciation_compute_lease(runtime, device):
    """Serialize real TTS/ASR work; GPU processes expose exactly one declared device."""
    if device not in {'cpu','cuda'}:raise ValueError('Pronunciation device must be explicitly cpu or cuda')
    runtime=Path(runtime);(runtime/'cache').mkdir(parents=True,exist_ok=True)
    if device=='cuda' and len([x for x in os.environ.get('CUDA_VISIBLE_DEVICES','').split(',') if x])!=1:
        raise RuntimeError('GPU inference must expose exactly one GPU through CUDA_VISIBLE_DEVICES')
    lock=runtime/'cache/compute-lease.lock'
    with lock.open('a+') as descriptor:
        fcntl.flock(descriptor,fcntl.LOCK_EX)
        journal=runtime/'logs/compute-lease.jsonl';journal.parent.mkdir(exist_ok=True)
        def log(state):
            with journal.open('a') as stream:stream.write(json.dumps({'pid':os.getpid(),'device':device,'state':state,'time':time.time()})+'\n')
        log('acquired')
        try:yield
        finally:
            gc.collect()
            if device=='cuda' and 'torch' in sys.modules:
                torch=sys.modules['torch']
                if torch.cuda.is_initialized():torch.cuda.synchronize();torch.cuda.empty_cache()
            log('released');fcntl.flock(descriptor,fcntl.LOCK_UN)


def synchronize_compute_lease(path, platform_state, *, owner, deadline):
    path = Path(path)
    current = json.loads(path.read_text())
    if current.get('smartcourseOwner') != owner:
        raise ValueError('The runtime compute owner does not match.')
    if not platform_state.get('id') or current.get('id') != platform_state['id']:
        raise ValueError('The platform snapshot belongs to another compute instance.')
    lease = platform_state.get('lease') or {}
    if lease.get('enable') and lease.get('type') == 'TIMING':
        native_end = ((lease.get('create_at') or 0) + (lease.get('duration') or 0)) / 1000
        if float(deadline) > native_end:
            raise ValueError('The application deadline exceeds the platform lease.')
    updated = {**platform_state, 'smartcourseOwner': owner, 'smartcourseDeadline': float(deadline)}
    stat = path.stat()
    pending = path.with_name(path.name + '.lease-pending')
    try:
        with pending.open('w') as stream:
            os.fchmod(stream.fileno(), 0o600)
            if hasattr(os, 'fchown'):
                os.fchown(stream.fileno(), stat.st_uid, stat.st_gid)
            json.dump(updated, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)
    return updated


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--state', required=True)
    parser.add_argument('--platform', required=True)
    parser.add_argument('--owner', required=True)
    parser.add_argument('--deadline', required=True, type=float)
    args = parser.parse_args()
    value = synchronize_compute_lease(args.state, json.loads(Path(args.platform).read_text()),
                                      owner=args.owner, deadline=args.deadline)
    print(json.dumps({'synchronized': True, 'status': value['status'],
                      'deadline': value['smartcourseDeadline']}))


if __name__ == '__main__':
    main()
