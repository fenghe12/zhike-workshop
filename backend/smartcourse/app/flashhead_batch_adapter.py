"""Own the bounded avatar worker while preserving model-independent checkpoints."""
import json
import os
import subprocess
import time
from pathlib import Path


def generate_batch(pages,reference,output_root,python,callback,total):
    from .deeppresenter_native import _verify_model_process
    output_root=Path(output_root).resolve();directory=output_root/'batch-runs';directory.mkdir(exist_ok=True)
    run=directory/('run-'+str(len(list(directory.glob('run-*')))+1));run.mkdir()
    jobs=run/'jobs.json';jobs.write_text(json.dumps({'referenceImage':str(Path(reference).resolve()),
        'outputRoot':str(output_root),'pages':pages},ensure_ascii=False,indent=2))
    root=Path(os.environ['SMARTCOURSE_ROOT']);source=Path(os.environ['SMARTCOURSE_FLASHHEAD_BATCH_SOURCE'])
    if not (source/'flash_head/src/pipeline/flash_head_pipeline.py').is_file():raise RuntimeError('已测量的数字人内存运行源码不存在。')
    env=os.environ.copy();env.update(CUDA_VISIBLE_DEVICES='0',WORLD_SIZE='1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',
        FLASHHEAD_SEQUENTIAL_CPU_OFFLOAD='1',FLASHHEAD_COMPILE_MODEL='0',FLASHHEAD_COMPILE_VAE='0',
        PYTHONDONTWRITEBYTECODE='1',
        PYTHONPATH=os.pathsep.join([str(Path(__file__).resolve().parents[1]),str(source),str(root/'repos/CyberVerse-local'),str(root/'repos/CyberVerse-local/models')]))
    for key in ('TMPDIR','TMP','TEMP'):env[key]=str(run/'tmp')
    (run/'tmp').mkdir();env['XDG_CACHE_HOME']=str(run/'cache');(run/'cache').mkdir()
    command=[str(python),'-B','-m','app.flashhead_batch_worker','--jobs',str(jobs)]
    with (run/'execution.log').open('ab') as log:
        process=subprocess.Popen(command,env=env,cwd=root/'repos/CyberVerse-local',stdout=log,stderr=log)
        seen=0
        try:
            while process.poll() is None:
                progress=jobs.with_suffix('.progress.json')
                if progress.is_file():
                    try:record=json.loads(progress.read_text())
                    except (OSError,ValueError):record={}
                    completed=len(record.get('pages',[]))
                    if completed!=seen:
                        seen=completed
                        if callback:callback(total-len(pages)+completed,total,record['pages'][-1]['page'])
                time.sleep(1)
            if process.returncode:raise RuntimeError('同模型数字人批量推理失败，实际原因保存在本讲 batch-runs 的 execution.log。')
        finally:
            if process.poll() is None:
                _verify_model_process(process,command,log);process.terminate()
                try:process.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    _verify_model_process(process,command,log);process.kill();process.wait()
