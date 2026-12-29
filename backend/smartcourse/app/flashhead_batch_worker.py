"""Same-model sequential avatar inference with one model load and measured memory."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
from pathlib import Path


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--jobs',required=True);args=parser.parse_args()
    request=Path(args.jobs).resolve();spec=json.loads(request.read_text());root=Path(os.environ['SMARTCOURSE_ROOT'])
    output_root=Path(spec['outputRoot']).resolve();reference=Path(spec['referenceImage']).resolve()
    if not reference.is_file():raise ValueError('实际讲者照片不存在。')
    for item in spec['pages']:
        if not Path(item['audio']).is_file() or not Path(item['output']).resolve().is_relative_to(output_root):
            raise ValueError('数字人批量输入缺少实际音频或输出不属于当前任务。')
        if item.get('checkpoint') and Path(item['checkpoint']).resolve().parent!=output_root.parent:
            raise ValueError('数字人进度记录不属于当前讲次。')
        if item.get('snapshot') and not Path(item['snapshot']).resolve().is_relative_to(output_root):
            raise ValueError('数字人输入副本不属于当前原始媒体目录。')
    import torch
    torch.set_num_threads(int(os.environ.get('SMARTCOURSE_AVATAR_CPU_THREADS','8')))
    available,total=torch.cuda.mem_get_info(0);budget=min(1600*1024**2,available-300*1024**2)
    if budget<1024**3:raise RuntimeError('实际可用显存不足，不能启动已测量的 FlashHead 内存运行方式。')
    torch.cuda.set_per_process_memory_fraction(budget/total,0);torch.cuda.reset_peak_memory_stats(0)
    import flash_head.generate_video as native
    from .flashhead_frame_writer import install_streaming_writer
    frame_sinks=install_streaming_writer(native)
    native.load_flash_head_runtime_config(root/'data/flashhead-official-25fps-20261028/config.yaml')
    original=native.get_pipeline;loaded={}
    def cached_pipeline(**options):
        key=tuple(sorted(options.items()))
        if key not in loaded:
            if loaded:raise ValueError('同一个数字人工作进程不能改变已批准的模型或设备。')
            loaded[key]=original(**options)
        return loaded[key]
    native.get_pipeline=cached_pipeline
    report={'method':'same_flashhead_lite_weights_bfloat16_sequential_cpu_offload',
        'configuration':str(root/'data/flashhead-official-25fps-20261028/config.yaml'),
        'initialFreeMiB':available/1024**2,'processBudgetMiB':budget/1024**2,'pages':[],'status':'running',
        'realVideoAcceptance':'pending_independent_final_review','startedAt':time.time()}
    progress=request.with_suffix('.progress.json')
    def save():
        report.update(peakAllocatedMiB=torch.cuda.max_memory_allocated(0)/1024**2,
                      peakReservedMiB=torch.cuda.max_memory_reserved(0)/1024**2)
        pending=progress.with_suffix('.new.json');pending.write_text(json.dumps(report,ensure_ascii=False,indent=2));pending.replace(progress)
    save()
    try:
        for item in spec['pages']:
            arguments=argparse.Namespace(ckpt_dir=str(root/'models/flashhead-lite-mirror'),
                wav2vec_dir=str(root/'models/wav2vec2-base-960h'),model_type='lite',
                cond_image=str(reference),cond_image_dir=None,audio_path=item['audio'],save_file=item['output'],
                audio_encode_mode='stream',base_seed=42,use_face_crop=False)
            native._validate_args(arguments)
            native.generate(arguments)
            video=Path(item['output'])
            if not video.is_file() or not video.stat().st_size:raise RuntimeError('真实数字人推理未产生本页视频。')
            sink=next((value for value in reversed(frame_sinks) if value.output.resolve()==video.resolve()),None)
            if sink is None or not sink.closed or not sink.frames:
                raise RuntimeError('数字人长时输出未使用逐段写入，不能继续整讲生成。')
            probe=json.loads(subprocess.check_output([os.environ.get('SMARTCOURSE_FFPROBE','ffprobe'),'-v','error',
                '-select_streams','v:0','-show_entries','stream=r_frame_rate','-of','json',str(video)],timeout=30))
            from fractions import Fraction
            if Fraction(probe['streams'][0]['r_frame_rate'])!=25:raise RuntimeError('实际数字人原始帧率与原配置 25 fps 不一致。')
            if item.get('checkpoint'):
                from .media_checkpoint import write_record
                shutil.copy2(item['audio'],item['snapshot']);write_record(item['checkpoint'],{'input':item['checkpointInput']})
            report['pages'].append({'page':item['page'],'audio':item['audio'],'video':str(video),
                'actualFramesWritten':sink.frames,'nativeFps':sink.fps,
                'frameWriter':'original_frame_values_and_original_encoder_incremental_write','finishedAt':time.time()})
            save()
        report['status']='inference_generated_pending_independent_review'
    except BaseException as error:
        report.update(status='failed',errorType=type(error).__name__,message=str(error));raise
    finally:
        for sink in frame_sinks:sink.close()
        report['finishedAt']=time.time();save()


if __name__=='__main__':main()
