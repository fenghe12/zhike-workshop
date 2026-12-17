"""Task-scoped FlashHead adapter with mandatory photo and audio inputs."""
import json
import os
import subprocess
import shutil
from pathlib import Path


class FlashHeadAvatarAgent:
    def __init__(self, workspace_root, ref_image):
        self.root = Path(workspace_root)
        self.reference = Path(ref_image)

    def cache_ready(self, task_id, timeline_json):
        """Allow CPU normalization only when every original media input matches."""
        from app.media_checkpoint import reference_version, read_record
        try:
            pages = json.loads(Path(timeline_json).read_text())['pages']
            output = self.root/task_id/'s4_output/avatars'
            if not pages or not output.is_dir() or not self.reference.is_file():
                return False
            version = reference_version(output, self.reference, 'photo')
            for page in pages:
                destination = output/f"page_{int(page['page_id']):03d}.mp4"
                raw = output/'raw'/destination.name
                audio = Path(page['wav_path'])
                snapshot = output/'raw'/(destination.stem+'.audio.wav')
                expected = {'taskRoot': str(self.root.resolve()), 'language': task_id,
                            'page': page['page_id'], 'photoVersion': version, 'duration': page['duration'],
                            'generationFps':25}
                if not (raw.is_file() and raw.stat().st_size and audio.is_file() and snapshot.is_file()
                        and read_record(destination.with_suffix('.input.json')).get('input') == expected
                        and snapshot.read_bytes() == audio.read_bytes()):
                    return False
            return True
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def run(self, task_id, timeline_json, progress_callback=None):
        if not self.reference.is_file():
            raise ValueError("当前任务缺少参考照片")
        remote_media = os.environ.get("SMARTCOURSE_REMOTE_MEDIA") == "1"
        mode = os.environ.get("SMARTCOURSE_FLASHHEAD_EXECUTION_MODE", "native")
        if mode not in {"native", "cpu-offload"}:
            raise ValueError("未知的显式 FlashHead 执行模式")
        if mode == "cpu-offload":
            if remote_media:
                raise ValueError("CPU 卸载与远程媒体模式同时启用，请明确选择单一执行方式")
            command = Path(os.environ.get("SMARTCOURSE_FLASHHEAD_OFFLOAD_COMMAND", ""))
        else:
            command = Path(os.environ.get("SMARTCOURSE_FLASHHEAD_COMMAND", ""))
        if not remote_media and not command.is_file():
            raise ValueError("当前显式 FlashHead 模式缺少实际启动程序")
        pages = json.loads(Path(timeline_json).read_text())["pages"]
        if not pages:
            raise ValueError("当前任务没有语音页面")
        output = self.root / task_id / "s4_output" / "avatars"
        output.mkdir(parents=True, exist_ok=True)
        raw_output = output / "raw"
        raw_output.mkdir(exist_ok=True)
        from app.media_checkpoint import reference_version,read_record,write_record
        photo_version=reference_version(output,self.reference,'photo')
        from concurrent.futures import ThreadPoolExecutor,as_completed
        from queue import Queue
        workers=1
        devices=Queue()
        for device in range(workers):devices.put(device)
        records=[]
        batch_python=os.environ.get('SMARTCOURSE_FLASHHEAD_BATCH_PYTHON') if mode == 'native' else None
        batch_generated=set()
        if batch_python and not remote_media:
            from app.flashhead_batch_adapter import generate_batch
            jobs=[]
            for page in pages:
                destination=output/f"page_{int(page['page_id']):03d}.mp4"
                raw_video=raw_output/destination.name;audio=Path(page['wav_path'])
                snapshot=raw_output/(destination.stem+'.audio.wav')
                expected={'taskRoot':str(self.root.resolve()),'language':task_id,'page':page['page_id'],
                    'photoVersion':photo_version,'duration':page['duration'],'generationFps':25}
                saved=read_record(destination.with_suffix('.input.json'))
                reused=saved.get('input')==expected and raw_video.is_file() and snapshot.is_file() and snapshot.read_bytes()==audio.read_bytes()
                if not reused:jobs.append({'page':page['page_id'],'audio':str(audio),'output':str(raw_video),
                    'checkpoint':str(destination.with_suffix('.input.json')),'snapshot':str(snapshot),'checkpointInput':expected})
            if jobs:
                generate_batch(jobs,self.reference,raw_output,Path(batch_python),progress_callback,len(pages))
                batch_generated={job['page'] for job in jobs}
        def generate(page):
            device=devices.get()
            try:
                audio = Path(page["wav_path"])
                if not audio.is_file():
                    raise ValueError("当前页面语音文件不存在")
                destination = output / f"page_{int(page['page_id']):03d}.mp4"
                raw_video = raw_output / destination.name
                log = destination.with_suffix(".log")
                checkpoint=destination.with_suffix('.input.json')
                snapshot=raw_output/(destination.stem+'.audio.wav')
                expected={'taskRoot':str(self.root.resolve()),'language':task_id,'page':page['page_id'],
                          'photoVersion':photo_version,'duration':page['duration'],'generationFps':25}
                saved=read_record(checkpoint)
                reuse=saved.get('input')==expected and raw_video.is_file() and snapshot.is_file() and snapshot.read_bytes()==audio.read_bytes()
                if reuse:
                    pass
                elif page['page_id'] in batch_generated:
                    if not raw_video.is_file():raise RuntimeError('批量生成结束但本页数字人原始视频缺失。')
                elif remote_media:
                    from app.remote_media import generate_avatar
                    generate_avatar(audio, self.reference, raw_video, device=device if workers>1 else None)
                else:
                    with log.open("w") as stream:
                        subprocess.run(["bash", str(command), str(audio), str(raw_video), str(self.reference)],
                                       stdout=stream, stderr=subprocess.STDOUT, check=True, timeout=900)
                def file_version(path):
                    stat=path.stat();return {'path':str(path.resolve()),'bytes':stat.st_size,'modifiedNs':stat.st_mtime_ns}
                normalization={'rawVideo':file_version(raw_video),'audio':file_version(audio),
                    'duration':float(page['duration']),'fps':float(os.environ.get('SMARTCOURSE_VIDEO_FPS','25'))}
                normalization_path=destination.with_suffix('.normalization.json')
                normalization_reused=destination.is_file() and read_record(normalization_path).get('input')==normalization
                if not normalization_reused:
                    self.normalize_video(raw_video, audio, destination, float(page["duration"]))
                    write_record(normalization_path,{'input':normalization})
                if not reuse:
                    shutil.copy2(audio,snapshot)
                    write_record(checkpoint,{'input':expected})
                if not destination.is_file() or destination.stat().st_size == 0:
                    raise RuntimeError("数字人模型未产生有效视频文件")
                return {'page_id':page['page_id'],'video_path':str(destination),'inferenceReused':reuse and page['page_id'] not in batch_generated,'normalizationReused':normalization_reused,
                        'reference_image':str(self.reference),'audio_path':str(audio)}
            finally:
                devices.put(device)
        pool=ThreadPoolExecutor(max_workers=workers,thread_name_prefix='avatar')
        try:
            if progress_callback:progress_callback(0,len(pages),None)
            futures=[pool.submit(generate,page) for page in pages]
            for completed,future in enumerate(as_completed(futures),1):
                record=future.result();records.append(record)
                if progress_callback:progress_callback(completed,len(pages),record['page_id'])
        finally:
            pool.shutdown(wait=False,cancel_futures=True)
        records.sort(key=lambda item:item['page_id'])
        result = {"total_pages": len(pages), "success_pages": len(records), "avatars_dir": str(output),
                  "engine": "flashhead", "requestedExecutionMode": mode, "configuredLauncher": str(command), "pages": records}
        (output.parent / "avatar_report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
        return result

    @staticmethod
    def normalize_video(raw_video, audio, destination, duration):
        ffprobe=os.environ.get('SMARTCOURSE_FFPROBE') or shutil.which('ffprobe')
        if not ffprobe:raise RuntimeError('缺少 FFprobe，无法检查数字人原始帧率')
        original=json.loads(subprocess.check_output([ffprobe,'-v','error','-select_streams','v:0',
            '-show_entries','stream=r_frame_rate,duration','-of','json',str(raw_video)],timeout=30))
        from fractions import Fraction
        if Fraction(original['streams'][0]['r_frame_rate'])!=25:
            raise RuntimeError('FlashHead 原始生成帧率须为 25 FPS，请检查模型推理配置并重新生成。')
        raw_duration=float(original['streams'][0]['duration'])
        if raw_duration+1/25+.001<float(duration):
            raise RuntimeError('数字人原始生成时长不足，不能通过复制最后一帧延长至配音时长。')
        ffmpeg = os.environ.get("SMARTCOURSE_FFMPEG") or shutil.which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError("缺少 FFmpeg")
        temporary = destination.with_name("." + destination.name)
        fps = float(os.environ.get("SMARTCOURSE_VIDEO_FPS", "25"))
        subprocess.run([ffmpeg, "-y", "-i", str(raw_video), "-i", str(audio),
                        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-preset", "veryfast",
                        "-vf", f"fps={fps},tpad=stop_mode=clone:stop_duration={1/fps}",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-t", str(duration),
                        "-movflags", "+faststart", str(temporary)],
                       check=True, capture_output=True, timeout=300)
        ffprobe=os.environ.get('SMARTCOURSE_FFPROBE') or shutil.which('ffprobe')
        if not ffprobe:raise RuntimeError('缺少 FFprobe，无法核对数字人视频时长')
        probe=json.loads(subprocess.check_output([ffprobe,'-v','error','-select_streams','v:0',
            '-show_entries','stream=duration','-of','json',str(temporary)],timeout=30))
        actual=float(probe['streams'][0]['duration'])
        if abs(actual-duration)>1/fps+.001:
            raise RuntimeError(f'数字人视频时长不完整：需要 {duration:.3f} 秒，实际 {actual:.3f} 秒')
        temporary.replace(destination)
