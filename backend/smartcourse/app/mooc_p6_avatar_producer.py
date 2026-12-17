"""Consume the real FlashHead completed protocol; retain the earlier native run."""
from pathlib import Path
from fractions import Fraction
import json,os,subprocess
from .mooc_p6_pronunciation_revision import read,stamp,save,versions,pcm,location


def generate_avatar(runner,task,root,code,plan,item):
    from flashhead_agent import FlashHeadAvatarAgent
    from .mooc_actual_quality_avatar import _actual_launcher_configuration
    from .config import configured_persistent_storage_root
    root=Path(root).resolve();folder=location(root)/'avatar';record_file=folder/'actual-completed-avatar-source-v2.json'
    if item['page']!=6 or item.get('actualGenerateWholePageAvatar')is not True:
        raise ValueError('This actual native pronunciation producer is limited to the declared P6 page.')
    if record_file.exists():
        record=read(record_file);versions(record['actualSourceFileVersions']);return record
    folder.mkdir(parents=True,exist_ok=True);material=item['actualPronunciationSourceMaterial'];wav=Path(material['actualSourceWave']).resolve();reference=runner._resolve_asset(task['assets']['referenceImage']).resolve();duration=len(pcm(wav))/48000;timeline=folder/'timeline.json'
    save(timeline,{'pages':[{'page_id':6,'wav_path':str(wav),'duration':duration}]})
    if os.environ['SMARTCOURSE_FLASHHEAD_EXECUTION_MODE']!='cpu-offload':raise ValueError('The explicitly selected original CPU-offload engine is not active.')
    agent=FlashHeadAvatarAgent(folder/'workspace',reference);output=folder/'workspace'/code/'s4_output';avatar=output/'avatars/page_006.mp4';raw=output/'avatars/raw/page_006.mp4';snapshot=raw.with_suffix('.audio.wav');completion_file=raw.with_name('page_006-actual-generation.json');report_file=output/'avatar_report.json';config_file=folder/'actual-real-launcher-argv-and-configuration.json';cached=agent.cache_ready(code,timeline)
    calls_now=0
    if raw.exists() and not cached:raise ValueError('Retain the existing native P6 run with mismatched inputs; do not repeat inference.')
    for key in ['TMPDIR','TMP','TEMP','XDG_CACHE_HOME']:
        p=folder/('cache'if key=='XDG_CACHE_HOME'else'tmp');p.mkdir(exist_ok=True);os.environ[key]=str(p)
    if cached:
        if not report_file.is_file()or not config_file.is_file():raise ValueError('The completed existing run lacks its actual report or launcher journal.')
        result=read(report_file);config=read(config_file)
    else:
        launcher=Path(os.environ['SMARTCOURSE_FLASHHEAD_OFFLOAD_COMMAND']).resolve()
        config_file,config,_=_actual_launcher_configuration(launcher,wav,raw,reference,folder,dict(os.environ),configured_persistent_storage_root().resolve())
        import fcntl
        lock_file=Path(os.environ['SMARTCOURSE_ROOT'])/'locks/actual-P6-pronunciation-media.lock';lock_file.parent.mkdir(exist_ok=True)
        with lock_file.open('a')as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            active=subprocess.check_output(['nvidia-smi','-i','0','--query-compute-apps=pid,process_name,used_memory','--format=csv,noheader'],text=True)
            if active.strip():raise ValueError('Preserve an existing GPU0 compute process; no inference was started.')
            previous=os.environ.get('SMARTCOURSE_VIDEO_FPS');os.environ['SMARTCOURSE_VIDEO_FPS']='30'
            try:result=agent.run(code,timeline);calls_now=1
            finally:
                if previous is None:os.environ.pop('SMARTCOURSE_VIDEO_FPS',None)
                else:os.environ['SMARTCOURSE_VIDEO_FPS']=previous
    if config['actualParsedConfiguration']!={k:plan['actualExpectedAvatarConfiguration'][k]for k in ['weights','faceCrop']}:
        raise ValueError('The actual native weights or crop differ from the reviewed original Lite configuration.')
    for key in ['actualLauncher','actualEntry','actualGeneratorSource','actualConfigFile']:
        if stamp(config[key]['path'])!=config[key]:raise ValueError('The real executed launcher/configuration source changed.')
    if(result['engine']!='flashhead' or result['requestedExecutionMode']!='cpu-offload' or result['total_pages']!=1 or result['success_pages']!=1 or len(result['pages'])!=1):
        raise ValueError('The actual completed agent report does not describe one successful original Lite page.')
    page=result['pages'][0]
    if(page['page_id']!=6 or Path(page['video_path']).resolve()!=avatar.resolve()or Path(page['audio_path']).resolve()!=wav or Path(page['reference_image']).resolve()!=reference):
        raise ValueError('The actual completed report has another image/audio/output binding.')
    completion=read(completion_file)
    if(completion['completed']is not True or completion['sameModel']!='FlashHead Lite' or completion['parameterDtype']!='bfloat16' or completion['nativeFps']!=25 or completion['width']!=512 or completion['height']!=512 or Path(completion['actualOutput']).resolve()!=raw.resolve()or completion['outputBytes']!=raw.stat().st_size):
        raise ValueError('The actual native completed protocol differs from the selected Lite precision or geometry.')
    if pcm(snapshot)!=pcm(wav):raise ValueError('The real whole-page native audio snapshot differs from current P6 PCM.')
    normalization=read(avatar.with_suffix('.normalization.json'))['input']
    if(normalization['rawVideo']!=stamp(raw)or normalization['audio']!=stamp(wav)or normalization['duration']!=duration or normalization['fps']!=30):
        raise ValueError('The actual 30fps normalization record has another real source.')
    probes={}
    for name,file,fps in [('native',raw,25),('normalized',avatar,30)]:
        streams=json.loads(subprocess.check_output([os.environ['SMARTCOURSE_FFPROBE'],'-v','error','-count_frames','-select_streams','v:0','-show_entries','stream=width,height,avg_frame_rate,nb_read_frames,duration','-of','json',str(file)],text=True))['streams']
        if len(streams)!=1:raise ValueError('The actual generated video stream is not unique.')
        probe=streams[0]
        if(probe['width'],probe['height'])!=(512,512)or Fraction(probe['avg_frame_rate'])!=fps or int(probe['nb_read_frames'])<=0:raise ValueError('The actual generated frame geometry/rate is invalid.')
        if abs(int(probe['nb_read_frames'])/fps-duration)>1/fps:raise ValueError('The real generated duration differs beyond one native rounding frame.')
        probes[name]=probe
    files=[p for p in folder.rglob('*')if p.is_file()];source_versions={**plan['actualSourceAssetVersions'],**{str(p.resolve()):stamp(p)for p in files},str(Path(__file__).resolve()):stamp(__file__)}
    record={'actualPage':6,'actualNormalizedAvatar':str(avatar),'actualNormalizedPageAudio':str(wav),'actualWholePageNativeAudioSnapshot':str(snapshot),'actualNativeAudioDriveScope':'whole_page_native','actualOriginalNativeAvatar':str(raw),'actualNativeGenerationSourceRecords':[str(p)for p in files],'actualInputAudioBytesEqual':True,'actualNewModelCalls':1,'actualNewModelCallsDuringThisCopy':0,'actualNewModelCallsDuringThisInvocation':calls_now,'actualCompletedNativeProtocol':'completed_boolean_v1','actualOriginalRunRetained':True,'actualNativeCompletedRecord':str(completion_file),'actualActualLauncherConfiguration':str(config_file),'actualOriginalAgentReport':str(report_file),'actualAgentResult':result,'actualProbe':probes,'actualSourceFileVersions':source_versions,'actualFinalOrQ21Granted':False}
    save(record_file,record);return record
