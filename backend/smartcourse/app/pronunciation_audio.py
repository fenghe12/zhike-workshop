"""Single-sentence PCM replacement, measured loudness and canonical subtitle retiming."""
import json,math,os,re,subprocess,wave
from pathlib import Path
import numpy as np


def read_pcm(path):
    with wave.open(str(path)) as stream:
        if stream.getsampwidth()!=2 or stream.getnchannels()!=1:raise ValueError('M1 requires mono PCM16')
        return np.frombuffer(stream.readframes(stream.getnframes()),dtype='<i2').copy(),stream.getframerate()


def write_pcm(path,pcm,rate):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    with wave.open(str(path),'wb') as stream:
        stream.setparams((1,2,rate,0,'NONE','not compressed'));stream.writeframes(np.asarray(pcm,dtype='<i2').tobytes())


def ffmpeg_loudness(path):
    result=subprocess.run([os.environ['SMARTCOURSE_FFMPEG'],'-hide_banner','-i',str(path),'-af',
        'loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json','-f','null','-'],capture_output=True,text=True,check=True,env=dict(os.environ))
    matches=re.findall(r'\{\s*"input_i".*?\}',result.stderr,re.S)
    if not matches:raise RuntimeError('FFmpeg did not return measured loudness')
    values=json.loads(matches[-1])
    if not math.isfinite(float(values['input_i'])):raise ValueError('Integrated loudness is not measurable')
    return values


def normalize_sentence(source,destination):
    measured=ffmpeg_loudness(source)
    options='loudnorm=I=-16:TP=-1.5:LRA=11:linear=true:'+':'.join([
        'measured_I='+measured['input_i'],'measured_TP='+measured['input_tp'],
        'measured_LRA='+measured['input_lra'],'measured_thresh='+measured['input_thresh'],'offset='+measured['target_offset']])
    subprocess.run([os.environ['SMARTCOURSE_FFMPEG'],'-y','-i',str(source),'-af',options,
        '-ar','24000','-ac','1','-c:a','pcm_s16le',str(destination)],capture_output=True,check=True,env=dict(os.environ))


def short_level(samples,rate):
    import pyloudnorm as pyln
    data=np.asarray(samples,dtype=np.float64)/32768
    if not np.any(data):return None
    meter=pyln.Meter(rate)
    for filter in meter._filters.values():data=filter.apply_filter(data)
    power=float(np.mean(data*data))
    return -0.691+10*math.log10(power) if power else None


def boundary_metrics(left,right,rate):
    a,b=short_level(left,rate),short_level(right,rate)
    same_silence=not np.any(left) and not np.any(right)
    lufs_difference=0.0 if same_silence else abs(a-b) if a is not None and b is not None else None
    p,q=float(np.mean(np.asarray(left,dtype=float)**2)),float(np.mean(np.asarray(right,dtype=float)**2))
    energy_difference=0.0 if p==q==0 else abs(10*math.log10(p/q)) if p and q else None
    step=abs(float(left[-1])-float(right[0]))/32768
    return {'left50msUngatedLufs':a,'right50msUngatedLufs':b,'loudnessDifferenceLufs':lufs_difference,
            'shortTimeEnergyJumpDb':energy_difference,'amplitudeStep':step,'bothDigitalSilence':same_silence,
            'method':'50ms BS.1770 K-weighted power; two actual all-zero windows have zero difference'}


def prepare_replacement(raw,output,original,first,last,rate,*,sentence_paths):
    before,original_path,after=sentence_paths
    levels=[float(ffmpeg_loudness(path)['input_i']) for path in sentence_paths]
    if abs(levels[0]-levels[2])>3:
        raise ValueError('相邻两句响度差超过 3 LUFS，无法同时满足匹配要求')
    target_lufs=(levels[0]+levels[2])/2
    raw_lufs=float(ffmpeg_loudness(raw)['input_i'])
    samples,sample_rate=read_pcm(raw)
    samples=samples.astype(np.float64)*10**((target_lufs-raw_lufs)/20)
    if sample_rate!=rate:raise ValueError('Replacement sample rate differs from the lecture')
    old=original[first:last].astype(np.float64);new=samples.astype(np.float64)
    fade=round(rate*.015);window=round(rate*.05)
    if min(len(old),len(new))<=window*4 or first<window or last+window>len(original):
        raise ValueError('Selected sentence lacks complete 50ms contexts for measured replacement')
    cosine=.5-.5*np.cos(np.linspace(0,np.pi,fade))
    new[:fade]=old[:fade]*(1-cosine)+new[:fade]*cosine
    new[-fade:]=new[-fade:]*(1-cosine)+old[-fade:]*cosine
    # Match edge levels inside the replaced sentence; adjacent sentence PCM is untouched.
    for reverse,context in [(False,original[first-window:first]),(True,original[last:last+window])]:
        data=new[::-1] if reverse else new
        target=short_level(context,rate);current=short_level(new[-window:] if reverse else new[:window],rate)
        if target is None:gain=0.0
        elif current is None:raise ValueError('Cannot match a silent replacement edge to a non-silent context')
        else:
            weighted_db=target-current
            rms_db=10*math.log10(np.mean(context.astype(float)**2)/np.mean(data[:window]**2))
            # Reserve headroom for PCM16 rounding while respecting both edge metrics.
            gain=10**((weighted_db+np.clip(rms_db-weighted_db,-.93,.93))/20)
        if target is not None:
            # Choose on the actual quantized signal, especially for near-silent PCM16 tails.
            candidates=[]
            for correction in np.linspace(-1.0,1.0,41):
                candidate=gain*10**(correction/20)
                edge=np.rint(data[:window]*candidate)
                if np.max(np.abs(edge))>32767:continue
                level=short_level(edge[::-1] if reverse else edge,rate)
                if level is None:continue
                energy=abs(10*math.log10(np.mean(context.astype(float)**2)/np.mean(edge**2)))
                candidates.append((max(abs(level-target),energy/4),candidate))
            if not candidates:raise ValueError('No measurable edge gain without clipping')
            gain=min(candidates)[1]
        data[:window]*=gain
        blend=.5-.5*np.cos(np.linspace(0,np.pi,window))
        data[window:2*window]*=gain+(1-gain)*blend
    if np.max(np.abs(new))>32767:raise ValueError('Boundary gain would clip the replacement PCM')
    changed=np.rint(new).astype('<i2');write_pcm(output,changed,rate)
    measured=ffmpeg_loudness(output)
    boundaries=[boundary_metrics(original[first-window:first],changed[:window],rate),
                boundary_metrics(changed[-window:],original[last:last+window],rate)]
    differences=[abs(float(measured['input_i'])-levels[j]) for j in (0,2)]
    if max(differences)>1.5:raise ValueError('局部改音与相邻句响度差超过 1.5 LUFS')
    return changed,{'contextLufs':levels,'targetLufs':target_lufs,'neighborDifferencesLufs':differences,'integratedLufs':float(measured['input_i']),'ffmpegLoudness':measured,'fadeMilliseconds':15,
        'boundaries':boundaries,'sampleRate':rate,'samples':len(changed)}


def locate_sentences(full_path,sentence_dir):
    original,rate=read_pcm(full_path);data=original.tobytes();cursor=0;rows=[]
    for path in sorted(Path(sentence_dir).glob('*.wav')):
        samples,sr=read_pcm(path)
        if sr!=rate:raise ValueError('Sentence and full audio sample rates differ')
        start=data.find(samples.tobytes(),cursor)
        if start<0 or start%2:raise ValueError('Sentence PCM is absent from the full lecture: '+path.name)
        rows.append({'id':path.stem,'path':str(path),'startSample':start//2,'endSample':start//2+len(samples)})
        cursor=start+len(samples)*2
    if not rows:raise ValueError('No real sentence PCM files were found')
    return rows,original,rate


SRT_TIME=re.compile(r'(\d\d):(\d\d):(\d\d),(\d{3})')


def srt_blocks(text):
    parts=re.split(r'(\r?\n[ \t]*\r?\n)',text)
    blocks=[]
    for index in range(0,len(parts),2):
        if not parts[index].strip():continue
        lines=parts[index].splitlines(keepends=True)
        if len(lines)<2 or not lines[0].strip().lstrip('\ufeff').isdigit() or '-->' not in lines[1]:
            raise ValueError('Subtitle block is not valid SRT')
        if len(list(SRT_TIME.finditer(lines[1])))!=2:raise ValueError('Subtitle timecode line must contain two times')
        blocks.append((index,lines))
    return parts,blocks


def transform_srt_timecodes(text,replace):
    parts,blocks=srt_blocks(text)
    for index,lines in blocks:
        lines[1]=SRT_TIME.sub(replace,lines[1]);parts[index]=''.join(lines)
    return ''.join(parts)


def retime_subtitles(text,old_start,old_end,delta,*,canonical_sentence=None,replacement_interval=None):
    def seconds(match):return int(match[1])*3600+int(match[2])*60+int(match[3])+int(match[4])/1000
    def formatted(seconds):
        value=round(seconds*1000);hour,value=divmod(value,3600000);minute,value=divmod(value,60000);second,ms=divmod(value,1000)
        return f'{hour:02}:{minute:02}:{second:02},{ms:03}'
    parts,blocks=srt_blocks(text);selected_count=0
    for index,lines in blocks:
        matches=list(SRT_TIME.finditer(lines[1]));start,end=map(seconds,matches)
        body=''.join(''.join(lines[2:]).split())
        selected=canonical_sentence is not None and body==''.join(canonical_sentence.split()) and start<old_end and end>old_start
        if selected:
            if replacement_interval is None:raise ValueError('Selected subtitle needs actual replacement ASR times')
            selected_count+=1;values=iter(replacement_interval)
            lines[1]=SRT_TIME.sub(lambda _:formatted(next(values)),lines[1])
        else:
            lines[1]=SRT_TIME.sub(lambda match:formatted(seconds(match)+(delta if seconds(match)>=old_end-.0005 else 0)),lines[1])
        parts[index]=''.join(lines)
    if canonical_sentence is not None and selected_count!=1:raise ValueError('Selected canonical sentence must identify exactly one existing subtitle cue')
    return ''.join(parts)


def subtitle_body(text):
    return transform_srt_timecodes(text,lambda _: '<TIME>')


TIME_FIELDS={'start','end','start_time','end_time','time','timeSec','timestamp','triggerTime'}
SAMPLE_FIELDS={'startSample','endSample','sample'}


def shift_anchors(value,old_end,delta,rate):
    if isinstance(value,list):return [shift_anchors(row,old_end,delta,rate) for row in value]
    if not isinstance(value,dict):return value
    result={}
    for key,item in value.items():
        if isinstance(item,(int,float)) and not isinstance(item,bool) and key in TIME_FIELDS and item>=old_end-1e-8:
            result[key]=item+delta
        elif isinstance(item,int) and not isinstance(item,bool) and key in SAMPLE_FIELDS and item>=round(old_end*rate):
            result[key]=item+round(delta*rate)
        else:result[key]=shift_anchors(item,old_end,delta,rate)
    return result
