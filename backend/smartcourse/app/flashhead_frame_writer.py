"""Write original FlashHead frames incrementally with unchanged encoder settings."""
from pathlib import Path
import os
import subprocess


class StreamingFrames:
    def __init__(self,output,audio,fps):
        import imageio
        self.output=Path(output);self.audio=Path(audio);self.fps=fps;self.frames=0;self.closed=False
        self.output.parent.mkdir(parents=True,exist_ok=True)
        self.intermediate=self.output.with_name(self.output.stem+'_tmp.mp4')
        self.writer=imageio.get_writer(str(self.intermediate),format='mp4',mode='I',fps=fps,
            codec='h264',ffmpeg_params=['-bf','0'])

    def append(self,frames):
        import numpy as np
        values=frames.numpy()
        if not np.isfinite(values).all():raise ValueError('实际数字人模型输出含无效像素，不能写成通过的视频。')
        values=values.astype(np.uint8)
        for frame in values:self.writer.append_data(frame);self.frames+=1

    def close(self):
        if not self.closed:self.writer.close();self.closed=True

    def finish(self):
        self.close()
        if not self.frames:raise ValueError('实际数字人模型没有输出视频画面。')
        subprocess.run([os.environ.get('SMARTCOURSE_FFMPEG','ffmpeg'),'-y','-v','error','-i',str(self.intermediate),
            '-i',str(self.audio),'-c:v','copy','-c:a','aac','-shortest',str(self.output)],check=True)
        self.intermediate.unlink()
        return {'actualFramesWritten':self.frames,'nativeFps':self.fps,'method':'original_frames_and_encoder_incremental_write'}


def install_streaming_writer(native):
    active=[];original=native.save_video
    def factory(arguments,parameters):
        sink=StreamingFrames(arguments.save_file,arguments.audio_path,parameters['tgt_fps']);active.append(sink);return sink
    def save(frames,video_path,audio_path,fps):
        if isinstance(frames,StreamingFrames):return frames.finish()
        return original(frames,video_path,audio_path,fps)
    native._MOOC_FRAME_FACTORY=factory;native.save_video=save
    return active
