"""Single-device worker supervision and benchmark admission."""
import json
import os
from pathlib import Path
import subprocess
import time
from app.compute_lease import pronunciation_compute_lease

ENGINES=('Vidu-S3-Avatar-Mini','LongCat-Video-Avatar-1.6','OmniAvatar-14B','InfiniteTalk')

def sample(device):
    values=subprocess.check_output(['nvidia-smi','-i',device,'--query-gpu=memory.total,memory.free,memory.used,utilization.gpu','--format=csv,noheader,nounits'],text=True)
    total,free,used,util=map(int,values.split(','))
    return dict(at=time.time(),totalMiB=total,freeMiB=free,usedMiB=used,utilization=util)

def execute(engine,command,directory,output):
    root=Path(os.environ['SMARTCOURSE_M4_RUNTIME']).resolve()
    path=Path(directory).resolve()
    if engine not in ENGINES or not path.is_relative_to(root):raise ValueError('Unknown engine or runtime')
    path.mkdir(parents=True,exist_ok=True)
    output=Path(output).resolve()
    if not output.is_relative_to(path) or output.exists():raise ValueError('Expected a fresh output in this run')
    device=os.environ['CUDA_VISIBLE_DEVICES']
    if not device.isdecimal():raise RuntimeError('One numeric GPU ID required')
    with pronunciation_compute_lease(root,'cuda'):
        before=sample(device)
        if before['usedMiB']>=500 or before['freeMiB']<42000:
            raise RuntimeError(f'GPU unavailable: {before}')
        start=time.monotonic()
        readings=[before]
        with (path/'gpu.jsonl').open('x') as curve,(path/'inference.log').open('xb') as log:
            def record():
                readings.append(sample(device))
                print(json.dumps(readings[-1]),file=curve,flush=True)
            print(json.dumps(before),file=curve,flush=True)
            with subprocess.Popen(command,cwd=path,stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL) as proc:
                while proc.poll() is None:
                    try:proc.wait(timeout=1)
                    except subprocess.TimeoutExpired:record()
                code=proc.returncode
            elapsed=time.monotonic()-start
            record()
            for _ in range(10):
                if readings[-1]['usedMiB']<500:break
                time.sleep(1)
                record()
        peak=max(x['usedMiB'] for x in readings)
        oom='out of memory' in (path/'inference.log').read_text(errors='replace').lower()
        result=dict(engine=engine,wallSeconds=elapsed,exitCode=code,peak_vram_mb=peak,residualMiB=readings[-1]['usedMiB'],oom=oom)
        (path/'resource.json').write_text(json.dumps(result,indent=2))
        if code or peak>42000 or oom or result['residualMiB']>=500:raise RuntimeError(str(result))
        raw=subprocess.check_output([os.environ['SMARTCOURSE_FFPROBE'],'-v','error','-count_frames','-select_streams','v:0','-show_entries','stream=duration,nb_read_frames,width,height','-of','json',str(output)])
        stream=json.loads(raw)['streams'][0]
        if int(stream['nb_read_frames'])<1:raise RuntimeError('Empty render')
        return dict(result,video=str(output),stream=stream,sec_per_video_sec=elapsed/float(stream['duration']))

def choose(records):
    eligible=[]
    for r in records:
        if r['engine'] not in ENGINES or r.get('status')!='MEASURED':continue
        if (r['oom'] or r['peak_vram_mb']>42000 or r['residualMiB']>=500 or r['wallSeconds']>1800
                or min(r['lseC'])<4 or max(map(abs,r['offsets']))>.16 or r['handErrors']
                or r['boundarySpeed']>=3 or r['deltaE']>3.5 or r['visualReview']!='APPROVED'):continue
        eligible.append(r)
    measured={r['engine'] for r in records if r.get('status')=='MEASURED' and r['engine'] in ENGINES}
    if len(measured)<2 or not eligible:raise RuntimeError('No qualified comparison with two measured models')
    return max(eligible,key=lambda r:(r['visualScore'],min(r['lseC']),-r['boundarySpeed'],-r['deltaE'],-r['wallSeconds']))['engine']


def longcat(audio,reference,prompt,job,context=None):
    """Launch the local INT8/DMD worker on clean narration at its native 25 fps."""
    import sys,math,wave
    root=Path(os.environ['SMARTCOURSE_M4_RUNTIME']).resolve()
    job=Path(job).resolve()
    if not job.is_relative_to(root):raise ValueError('Unowned working directory')
    job.mkdir(parents=True,exist_ok=True)
    with wave.open(str(audio),'rb') as wavefile:
        if wavefile.getframerate()!=16000 or wavefile.getnchannels()!=1:raise ValueError('Expected 16 kHz mono')
        duration=wavefile.getnframes()/16000
    ck=root/'models/meituan-longcat/LongCat-Video-Avatar-1.6'
    code=root/'work/longcat-4090/run_demo_avatar_single_audio_to_video.py'
    from agents.s4_longcat_avatar_agent import LongCatAvatarAgent
    checks=LongCatAvatarAgent(str(code.parent),sys.executable,str(ck),(0,)).readiness()['checks']
    for folder,index in [(ck/'base_model_int8','quantized_model.safetensors.index.json'),
                         (ck.parent/'LongCat-Video/text_encoder','model.safetensors.index.json')]:
        parts=json.loads((folder/index).read_text())['weight_map'].values()
        if not all((folder/file).is_file() for file in set(parts)):raise FileNotFoundError('Incomplete '+str(folder))
    if not all(checks.values()):raise RuntimeError(str(checks))
    for file in [ck/'whisper-large-v3/model.safetensors',ck.parent/'LongCat-Video/vae/diffusion_pytorch_model.safetensors',ck/'scheduler/scheduler_config.json']:
        if not file.is_file():raise FileNotFoundError(file)
    data=job/'input.json'
    data.write_text(json.dumps(dict(prompt=prompt,cond_image=str(Path(reference).resolve()),cond_audio={'person1':str(Path(audio).resolve())})))
    segments=max(1,math.ceil((duration*25-13)/80))
    env=['env','HF_HUB_OFFLINE=1','TRANSFORMERS_OFFLINE=1','PYTHONPATH='+str(root/'envs/dit')+os.pathsep+os.environ['PYTHONPATH']]
    if context:
        segments=1
        env.extend(['M4_ANCHOR_VIDEO='+str(context['video']),'M4_ANCHOR_FRAMES='+str(context['frames'])])
    is_v16 = (ck/'loraA/lora.safetensors').is_file() and (ck/'loraB/lora.safetensors').is_file()
    cmd=env+[sys.executable,'-B','-m','torch.distributed.run','--standalone','--nproc_per_node=1',str(code),
        '--checkpoint_dir='+str(ck),'--context_parallel_size=1','--stage_1=ai2v','--input_json='+str(data),
        '--output_dir='+str(job),'--num_segments='+str(segments),'--resolution=480p','--ref_img_index=10',
        '--mask_frame_range=3',
        '--model_type='+('avatar-v1.6' if is_v16 else 'avatar-v1.5'),
        '--use_int8','--use_distill',
        '--lora_path='+('loraB/lora.safetensors' if is_v16 else 'lora/dmd_lora.safetensors')]
    if is_v16:
        cmd.extend(['--mix_steps=3','--mix_alpha=0.5'])
    output=job/('ai2v_demo_1.mp4' if segments==1 else f'video_continue_{segments}.mp4')
    return execute('LongCat-Video-Avatar-1.6',cmd,job,output)


def infinite_talk(audio,reference,prompt,job):
    """Execute the FP8 single-speaker 480p benchmark with CPU T5 and model offload."""
    import sys,wave
    from safetensors import safe_open
    root=Path(os.environ['SMARTCOURSE_M4_RUNTIME']).resolve()
    job=Path(job).resolve()
    if not job.is_relative_to(root):raise ValueError('Unowned working directory')
    job.mkdir(parents=True,exist_ok=True)
    with wave.open(str(audio),'rb') as f:
        if f.getnframes() not in (80000,160000) or (f.getframerate(),f.getnchannels())!=(16000,1):
            raise ValueError('Benchmark requires 5 or 10 seconds of 16 kHz mono speech')
    base=root/'models/Wan-AI/Wan2.1-I2V-14B-480P'
    w2v=root/'models/wav2vec2-base-960h'
    quant=root/'models/MeiGen-AI/InfiniteTalk/quant_models'
    dit=quant/'infinitetalk_single_fp8.safetensors'
    for path in [base/'config.json',base/'Wan2.1_VAE.pth',base/'models_clip_open-clip-xlm-roberta-large-vit-huge-14.pth',
                 base/'google/umt5-xxl/spiece.model',base/'xlm-roberta-large/sentencepiece.bpe.model',
                 w2v/'pytorch_model.bin',dit.with_suffix('.json'),quant/'t5_map_fp8.json',Path(reference)]:
        if not path.is_file() or path.stat().st_size==0:raise FileNotFoundError(path)
    for path in [dit,quant/'t5_fp8.safetensors']:
        with safe_open(str(path),framework='np') as f:
            if not f.keys():raise ValueError('Empty checkpoint')
    request=job/'input.json'
    request.write_text(json.dumps(dict(prompt=prompt,cond_video=str(Path(reference).resolve()),
                                    cond_audio=dict(person1=str(Path(audio).resolve())))))
    source=root/'work/infinite-single'
    env=['env','HF_HUB_OFFLINE=1','TRANSFORMERS_OFFLINE=1','IMAGEIO_FFMPEG_EXE='+os.environ['SMARTCOURSE_FFMPEG'],
         'PYTHONPATH='+os.pathsep.join([str(source),str(root/'envs/infinite'),str(root/'envs/dit'),os.environ['PYTHONPATH']])]
    entry=source/'generate_infinitetalk.py'
    # Initialize inside the leased worker, before any model files are loaded.
    boot=('import runpy,sys,torch; torch.cuda.set_device(0); '
          'torch.cuda.set_per_process_memory_fraction(0.78,0); '
          'sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0],run_name="__main__")')
    cmd=env+[sys.executable,'-B','-c',boot,str(entry),'--task','infinitetalk-14B','--size','infinitetalk-480',
             '--ckpt_dir',str(base),'--wav2vec_dir',str(w2v),'--quant_dir',str(dit),'--quant','fp8',
             '--t5_cpu','--offload_model','True','--num_persistent_param_in_dit','15000000000','--mode','streaming',
             '--max_frame_num','250','--input_json',str(request),'--audio_save_dir',str(job/'speech'),
             '--base_seed','42','--save_file',str(job/'forward')]
    return execute('InfiniteTalk',cmd,job,job/'forward.mp4')


def wan2_2_s2v(audio,reference,prompt,job):
    """Execute Wan2.2-S2V-14B single-device benchmark with CPU T5 and model offload."""
    import sys
    root=Path(os.environ['SMARTCOURSE_M4_RUNTIME']).resolve()
    job=Path(job).resolve()
    if not job.is_relative_to(root):raise ValueError('Unowned working directory')
    job.mkdir(parents=True,exist_ok=True)
    code=root/'work/wan-single'
    ckpt=root/'models/Wan-AI/Wan2.2-S2V-14B'
    worker=root/'work/gpu_entry.py'
    target=job/'forward.mp4'
    cmd=[sys.executable,'-B',str(worker),'Wan2.2',str(code/'generate.py'),
         '--task','s2v-14B','--size','480*832','--ckpt_dir',str(ckpt),
         '--offload_model','True','--convert_model_dtype','--t5_cpu',
         '--image',str(Path(reference).resolve()),'--audio',str(Path(audio).resolve()),
         '--prompt',prompt,'--base_seed','42','--save_file',str(target)]
    return execute(ENGINES[3],cmd,job,target)


def omni_avatar(audio,reference,prompt,job):
    """Execute OmniAvatar-14B benchmark and collect demo_out result_000.mp4."""
    import sys,shutil
    root=Path(os.environ['SMARTCOURSE_M4_RUNTIME']).resolve()
    job=Path(job).resolve()
    if not job.is_relative_to(root):raise ValueError('Unowned working directory')
    job.mkdir(parents=True,exist_ok=True)
    code=root/'work/omni-single'
    worker=root/'work/gpu_entry.py'
    target=job/'forward.mp4'
    request=job/'input.txt'
    request.write_text(f"{prompt}@@{Path(reference).resolve()}@@{Path(audio).resolve()}\n",encoding='utf-8')
    shim=job/'omni_wrapper.py'
    shim.write_text(
        "import runpy,sys,shutil\n"
        "from pathlib import Path\n"
        "target=Path(sys.argv[1]).resolve()\n"
        "sys.path.insert(0,str(target.parents[1]))\n"
        "sys.argv=sys.argv[1:]\n"
        "runpy.run_path(str(target),run_name='__main__')\n"
        "hits=sorted(Path('demo_out').rglob('result_000*.mp4'),key=lambda p:p.stat().st_mtime)\n"
        "if hits:shutil.copy2(hits[-1], Path('forward.mp4'))\n",
        encoding='utf-8',
    )
    cmd=['env','HF_HUB_OFFLINE=1','TRANSFORMERS_OFFLINE=1',
         'PYTHONPATH='+str(code)+os.pathsep+os.environ.get('PYTHONPATH',''),
         sys.executable,'-B','-m','torch.distributed.run','--standalone','--nproc_per_node=1',
         str(worker),'OmniAvatar',str(shim),str(code/'scripts/inference.py'),
         '--config',str(code/'configs/inference.yaml'),'--input_file',str(request),'-hp','num_persistent_param_in_dit=6000000000']
    return execute('OmniAvatar-14B',cmd,job,target)


def vidu_s3(audio,reference,prompt,job,*,segments=None,avatar_size=(384,640),upscale=2):
    """Execute single-GPU Vidu S3-Avatar Mini (INT4 backbone + INT8 refiner + 2x NanoVSR) via LocAvatar sm_89."""
    import sys,wave
    from app.podium_choreography import build_vidu_prompt_segments
    root=Path(os.environ['SMARTCOURSE_M4_RUNTIME']).resolve()
    job=Path(job).resolve()
    if not job.is_relative_to(root):raise ValueError('Unowned working directory')
    job.mkdir(parents=True,exist_ok=True)
    import math
    with wave.open(str(audio),'rb') as wf:
        raw_dur=wf.getnframes()/float(wf.getframerate())
    duration=max(1.0,math.ceil(raw_dur*2.0-1e-6)/2.0)
    models=root/'models/locraftapp/vidu-s3-avatar-mini-int4'
    binary=root/'work/locavatar-build-sm89/bin/vidu_generate'
    if not binary.is_file():raise FileNotFoundError(binary)
    for req in [models/'avatar-mini-int4.json',
                models/'diffusion_models/vidu_s3_avatar_mini_backbone_int4.safetensors',
                models/'diffusion_models/vidu_s3_avatar_refiner_int8.safetensors',
                models/'text_encoders/vidu_s3_t5gemma_9b_int4/vidu_s3_t5gemma_9b_int4.safetensors',
                models/'vae/vidu_s3_lightvae_decoder_pruned.safetensors',
                Path(reference)]:
        if not req.is_file() or req.stat().st_size==0:raise FileNotFoundError(req)
    prompt_file=job/'prompt.json'
    if segments is not None:
        prompt_file.write_text(json.dumps(segments,ensure_ascii=False,indent=2),encoding='utf-8')
    else:
        prompt_file.write_text(json.dumps(build_vidu_prompt_segments(prompt,duration),ensure_ascii=False,indent=2),encoding='utf-8')
    import torch
    torch_root=Path(torch.__file__).parent
    nv=torch_root.parent/'nvidia'
    ld_parts=[str(torch_root/'lib'),str(nv/'cudnn/lib'),str(nv/'cuda_nvrtc/lib'),
              str(nv/'nvjitlink/lib'),str(nv/'cuda_runtime/lib'),str(nv/'cublas/lib'),
              str(nv/'nccl/lib'),'/root/fh2/smartcourse/envs/manim/lib']
    if os.environ.get('LD_LIBRARY_PATH'):ld_parts.append(os.environ['LD_LIBRARY_PATH'])
    wcache=root/'cache/vidu-weight-cache'
    wcache.mkdir(parents=True,exist_ok=True)
    target=job/'forward.mp4'
    cmd=['env',
         'LD_LIBRARY_PATH='+os.pathsep.join(ld_parts),
         'OMP_NUM_THREADS=8',
         'PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True',
         str(binary),
         '--model-root',str(models),
         '--image',str(Path(reference).resolve()),
         '--audio',str(Path(audio).resolve()),
         '--prompt-file',str(prompt_file),
         '--duration',f'{duration:.1f}','--exact-duration',
         '--avatar-size',str(avatar_size[0]),str(avatar_size[1]),
         '--seed','42','--cpu-threads','8','--benchmark',
         '--weight-cache',str(wcache),
         '--sage-attention','all',
         '--output',str(target)]
    if avatar_size[0]<=384:
        cmd.append('--cache-backbone-bf16')
    nanovsr=models/'upscale_models/nanovsr_644k_x4.safetensors'
    if upscale and nanovsr.is_file():
        cmd.extend(['--nanovsr',str(nanovsr),'--upscale',str(upscale)])
    return execute('Vidu-S3-Avatar-Mini',cmd,job,target)
