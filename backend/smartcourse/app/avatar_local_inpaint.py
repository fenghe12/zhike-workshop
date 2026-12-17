"""Frame selection, diffusion constraints and exact outside-mask compositing."""
import math
import numpy as np
import cv2

CONTEXT=16

def tier(operation,delta):
    if not math.isfinite(delta):raise ValueError('Invalid audio shift')
    if operation=='pronunciation_patch':return 1 if abs(delta)<=.15 else 2
    if operation=='avatar_expression_gesture_patch':return 2
    raise ValueError('Unknown avatar operation')

def boundaries(pose,hand_raised,audio,rate,t1,t2,fps=30,weights=(1.,1.,2.,4.)):
    pose=np.asarray(pose,float)
    audio=np.asarray(audio,float)
    if not np.isfinite(pose).all() or not np.isfinite(audio).all():raise ValueError('Missing pose or sound')
    n=len(pose)
    if not 0<=t1<t2<=n/fps or len(hand_raised)!=n:raise ValueError('Invalid gesture interval')
    energy=np.array([np.sqrt(np.mean(audio[round(i*rate/fps):round((i+1)*rate/fps)]**2)) for i in range(n)])
    if not np.isfinite(energy).all():raise ValueError('Audio does not cover video')
    angle=np.linalg.norm(pose,axis=1)
    speed=np.linalg.norm(np.gradient(pose,axis=0),axis=1)*fps
    cost=np.stack((angle,speed,np.asarray(hand_raised,float),energy),axis=1)@weights
    def candidates(lo,hi):
        return [i for i in range(max(CONTEXT,math.ceil(lo*fps)),min(n-CONTEXT,math.floor(hi*fps)+1))
                if energy[i]<10**(-35/20)]
    pairs=[(cost[i]+cost[j],j-i,i,j) for i in candidates(t1-1.5,t1) for j in candidates(t2,t2+1.5) if (j-i)%4==0]
    if not pairs:raise ValueError('No quiet pair aligned to 4k+1 frames with complete context')
    score,_,i,j=min(pairs)
    return dict(first=i,last=j,contextStart=i-CONTEXT,contextEndExclusive=j+CONTEXT+1,cost=float(score))

class DualAnchor:
    """Call after every scheduler step with the next noise level. Layout B,C,T,H,W."""
    def __init__(self,original,noise,add_noise):
        import torch
        if original.ndim!=5 or original.shape!=noise.shape or original.shape[2]<11:raise ValueError('Invalid latent context')
        self.original=original
        self.noise=noise
        self.add_noise=add_noise
        t=original.shape[2]
        x=torch.arange(t,device=original.device,dtype=torch.float32)
        distance=torch.minimum(x,t-1-x)-CONTEXT//4
        self.mask=(.5-.5*torch.cos(torch.pi*(distance/4).clamp(0,1))).view(1,1,t,1,1).to(original.dtype)
    def constrain(self,prediction,next_timestep):
        if prediction.shape!=self.original.shape:raise ValueError('Mismatched denoising trajectory')
        z=self.original if next_timestep is None else self.add_noise(self.original,self.noise,next_timestep)
        return z*(1-self.mask)+prediction*self.mask

def jaw_mask(shape,landmarks):
    h,w=shape[:2]
    xy=np.asarray(landmarks,dtype=np.float32)[:,:2]*[w,h]
    if len(xy)!=478 or not np.isfinite(xy).all():raise ValueError('FaceLandmarker requires 478 valid points')
    contour=xy[[61,37,0,267,291,361,288,397,365,379,378,400,377,152,148,176,149,150,136,172,58,132]]
    center=contour.mean(0)
    poly=np.rint(center+1.2*(contour-center)).astype(np.int32)
    mask=np.zeros((h,w),np.uint8)
    cv2.fillConvexPoly(mask,cv2.convexHull(poly),255)
    mask[:max(0,round(xy[2,1]))]=0
    sigma=max(1.,np.linalg.norm(xy[61]-xy[291])*.045)
    feather=cv2.GaussianBlur(mask.astype(np.float32)/255,(0,0),sigma)
    return np.clip(np.where(mask,feather,0),0.0,1.0).astype(np.float32)

def blend(original,generated,alpha):
    if generated.shape!=original.shape or alpha.shape!=original.shape[:2] or not np.any(alpha>0):raise ValueError('Missing aligned foreground')
    if not np.isfinite(alpha).all() or alpha.min()<0 or alpha.max()>1:raise ValueError('Invalid matte')
    a,b=original.astype(np.float32),generated.astype(np.float32)
    mask=alpha
    detail=[]
    for level in range(4):
        low_a,low_b=cv2.pyrDown(a),cv2.pyrDown(b)
        up=lambda frame:cv2.pyrUp(frame,dstsize=(a.shape[1],a.shape[0]))
        detail.append((a-up(low_a))*(1-mask[...,None])+(b-up(low_b))*mask[...,None])
        a,b,mask=low_a,low_b,cv2.pyrDown(mask)
    patch=a
    for layer in reversed(detail):
        patch=cv2.pyrUp(patch,dstsize=(layer.shape[1],layer.shape[0]))+layer
    out=np.uint8(np.rint(np.clip(patch,0,255)))
    out[alpha==0]=original[alpha==0]
    return out


def track_context(source,rect,a,b,folder):
    """Read one lecturer crop at original rate. Coordinates are relative to the crop."""
    from .risk_face_models import RiskFaceModels
    from .risk_signals import hand_features
    from .mooc_risk_qa import extract_audio16k
    import mediapipe as mp
    import os
    from pathlib import Path
    video=cv2.VideoCapture(str(source))
    if abs(video.get(5)-30)>.001:raise ValueError('Expected 30 fps')
    n=int(video.get(7));x,y,w,h=rect
    audio,rate=extract_audio16k(source,folder/'before.wav')
    first=max(0,math.floor((a-1.5)*30)-CONTEXT-1)
    last=min(n,math.ceil((b+1.5)*30)+CONTEXT+2)
    video.set(1,first)
    faces=RiskFaceModels(Path(os.environ['SMARTCOURSE_M4_RUNTIME'])/'models')
    frames=[];points=[];pose=[];raised=[]
    try:
        with mp.solutions.hands.Hands(max_num_hands=2) as hands:
            for i in range(first,last):
                ok,img=video.read()
                if not ok:raise ValueError('Incomplete source')
                crop=img[y:y+h,x:x+w].copy()
                measure=faces.measure(crop,i/30,identity=False)
                if not measure['faceFound']:raise ValueError(f'Unable to locate lecturer at frame {i}')
                lm=measure['landmarks'][:,:2]
                eyes=lm[263]-lm[33]
                mid=(lm[263]+lm[33])/2
                width=np.linalg.norm(eyes)
                pose.append([*(lm[1]-mid)/width-[0,.43],math.atan2(eyes[1],eyes[0])])
                detected=hand_features(crop,hands,i/30)['hands']
                raised.append(not detected or any(row['wrist'][1]<.54 for row in detected))
                frames.append(crop);points.append(lm)
    finally:
        video.release()
        faces.close()
    cut=boundaries(pose,raised,audio[round(first*rate/30):round(last*rate/30)],rate,a-first/30,b-first/30)
    return first,cut,frames,points


def require_engine():
    from agents.s4_v2_avatar_agent import choose,ENGINES
    import os,json
    from pathlib import Path
    if not os.environ.get('SMARTCOURSE_M4_RUNTIME'):
        raise RuntimeError('未配置 M4 持久化目录')
    path=Path(os.environ['SMARTCOURSE_M4_RUNTIME'])/'engine-benchmark.json'
    if not path.is_file():raise RuntimeError('数字人模型尚未完成同条件测试，未执行重绘')
    selection=json.loads(path.read_text())
    if not selection.get('winner'):raise RuntimeError('当前没有通过实测的数字人模型，未执行重绘')
    winner=choose(selection['candidates'])
    if winner!=selection['winner'] or winner not in ('Vidu-S3-Avatar-Mini','LongCat-Video-Avatar-1.6'):raise RuntimeError('缺少胜出模型的双锚点重绘适配器')
    return winner


def repair_video(source,output,intent,rect,*,audio=None,delta=0):
    from agents.s4_v2_avatar_agent import longcat,vidu_s3
    from .podium_choreography import build_vidu_prompt_segments
    from .avatar_review import inspect
    from pathlib import Path
    import json,os,subprocess,uuid,shutil
    import mediapipe as mp
    root=Path(os.environ['SMARTCOURSE_M4_RUNTIME']).resolve()
    winner=require_engine()
    level=tier(intent['operation'],delta)
    work=root/'jobs'/uuid.uuid4().hex
    work.mkdir(parents=True)
    ff=os.environ['SMARTCOURSE_FFMPEG']
    start,end=intent['startSec'],intent['endSec']
    offset,bounds,frames,points=track_context(source,rect,start,end,work)
    i,j=bounds['first'],bounds['last']
    left,right=offset+i,offset+j
    changed=round(delta*30)
    target=j-i+1+changed
    if target<=1:raise ValueError('Empty repair interval')
    x,y,w,h=rect
    inner=4*round((target-1)*25/120)+1
    if inner<5:raise ValueError('No latent span')
    idx=[*range(i-CONTEXT,i),*np.rint(np.linspace(i,j,inner)).astype(int),*range(j+1,j+1+CONTEXT)]
    ref=work/'first.png'
    clean=work/'speech.wav'
    gesture=intent.get('parameters',{}).get('gesture',{})
    prev_cuda=os.environ.get('CUDA_VISIBLE_DEVICES')
    if winner=='Vidu-S3-Avatar-Mini':
        if not cv2.imwrite(str(ref),frames[i-CONTEXT]):raise IOError('Reference frame write')
        begin=max(0.0,(left-CONTEXT)/30.0)
        seg_dur=(target+2*CONTEXT)/30.0
        vidu_dur=max(1.0,math.ceil(seg_dur*2.0-1e-6)/2.0)
        subprocess.run([ff,'-nostdin','-v','error','-ss',f'{begin:.6f}','-i',str(audio or source),'-af','apad','-t',f'{vidu_dur:.1f}','-vn','-ar','16000','-ac','1',str(clean)],check=True)
        return_desc=None
        if level==1:
            overview='In <Scene1>, <Subject1> speaks clearly with steady head pose, calm expression, and crisp lip articulation.'
            expr_desc='She holds the exact calm academic expression and head orientation from the first frame.'
            action_desc='She keeps her posture, shoulders, and separated waist-level hands steady while articulating each syllable clearly.'
        elif gesture.get('target'):
            overview='In <Scene1>, <Subject1> smiles warmly, presents gently toward screen left with an open relaxed right palm, then smoothly lowers her hand back to her waist.'
            expr_desc='Her cheeks lift into a warm, genuine smile with friendly bright eyes.'
            action_desc='She smoothly gestures slightly toward screen left near waist-to-chest height with her open relaxed right palm and five natural fingers, keeping her entire right hand well inside the frame away from the left border while her left hand stays calm and separated.'
            return_desc='Holding a warm friendly smile, she smoothly lowers her right hand back down to her calm waist-level starting position beside her torso so both hands return comfortably to neutral posture by the end of the segment.'
        else:
            overview='In <Scene1>, <Subject1> delivers the extended phrase smoothly with natural lip motion and calm posture.'
            expr_desc='She holds a calm, attentive academic expression with relaxed cheeks and natural gaze.'
            action_desc='She stands poised behind the wooden podium with subtle natural head nods and both hands comfortably apart near waist level.'
        segs=build_vidu_prompt_segments(action_desc,vidu_dur,shot_overview=overview,expr_desc=expr_desc,dynamic_action=action_desc,return_action=return_desc,blink_every_other=True)
        os.environ['CUDA_VISIBLE_DEVICES']='0'
        try:
            render=vidu_s3(clean,ref,action_desc,work/'gpu',segments=segs,avatar_size=(384,640),upscale=2)
        finally:
            if prev_cuda is None:os.environ.pop('CUDA_VISIBLE_DEVICES',None)
            else:os.environ['CUDA_VISIBLE_DEVICES']=prev_cuda
        generated=cv2.VideoCapture(render['video'])
        gen_fps=float(generated.get(5) or 24.0)
        raw_gen=[]
        try:
            while True:
                ok,im=generated.read()
                if not ok:break
                raw_gen.append(cv2.resize(im,(w,h),interpolation=cv2.INTER_CUBIC))
        finally:generated.release()
        if len(raw_gen)<4:raise ValueError('Truncated Vidu-S3 GPU render')
        total_30=target+2*CONTEXT
        decoded=[]
        for pos in range(total_30):
            src_f=min(len(raw_gen)-1.0,(pos/30.0)*gen_fps)
            f0=int(math.floor(src_f))
            f1=min(len(raw_gen)-1,f0+1)
            frac=src_f-f0
            if frac<1e-4 or f0==f1:
                decoded.append(raw_gen[f0])
            else:
                decoded.append(cv2.addWeighted(raw_gen[f0],1.0-frac,raw_gen[f1],frac,0.0))
        use_30_index=True
    else:
        anchor=work/'anchors.mp4'
        with subprocess.Popen([ff,'-nostdin','-v','error','-f','rawvideo','-s',f'{w}x{h}','-pix_fmt','bgr24','-r','25','-i','-','-c:v','libx264rgb','-crf','0',str(anchor)],stdin=subprocess.PIPE) as proc:
            for k in idx:proc.stdin.write(frames[k].tobytes())
            proc.stdin.close()
            if proc.wait():raise RuntimeError('Context encode failed')
        if not cv2.imwrite(str(ref),frames[idx[0]]):raise IOError('Reference frame write')
        begin=left/30-CONTEXT/25
        if begin<0:raise ValueError('Insufficient speech context')
        subprocess.run([ff,'-nostdin','-v','error','-ss',str(begin),'-i',str(audio or source),'-t',str(len(idx)/25),'-vn','-ar','16000','-ac','1',str(clean)],check=True)
        prompt='A university lecturer speaking naturally in a fixed camera shot. '+intent['instruction']
        if gesture.get('target'):
            vx,vy=gesture['target']['direction']
            elevation='upward' if vy<0 else 'downward'
            prompt+=f" Use the instructor's {gesture['hand']} hand to point toward screen left, {elevation} by {math.degrees(math.atan2(abs(vy),abs(vx))):.1f} degrees. Follow the indicated point with the gaze."
        render=longcat(clean,ref,prompt,work/'gpu',dict(video=anchor,frames=len(idx)))
        generated=cv2.VideoCapture(render['video'])
        decoded=[]
        try:
            for k in idx:
                ok,im=generated.read()
                if not ok:raise ValueError('Truncated GPU render')
                decoded.append(cv2.resize(im,(w,h),interpolation=cv2.INTER_CUBIC))
        finally:generated.release()
        use_30_index=False
    cap=cv2.VideoCapture(str(source))
    width,height=int(cap.get(3)),int(cap.get(4))
    count=int(cap.get(7))
    result=work/'result.mp4'
    cmd=[ff,'-nostdin','-v','error','-f','rawvideo','-pix_fmt','bgr24','-s',f'{width}x{height}','-r','30','-i','pipe:0','-i',str(audio or source),'-map','0:v','-map','1:a','-c:v','libx264rgb','-preset','veryfast','-crf','0','-c:a','alac',*(['-shortest'] if audio is None else []),str(result)]
    align_faces=None
    mask_faces=None
    if level==1:
        from .risk_face_models import RiskFaceModels
        align_faces=RiskFaceModels(root/'models')
        mask_faces=RiskFaceModels(root/'models')
    with mp.solutions.selfie_segmentation.SelfieSegmentation(model_selection=0) as seg,subprocess.Popen(cmd,stdin=subprocess.PIPE) as enc:
        pos=-1
        try:
          for k in range(count+changed):
            inside=left<=k<=right+changed
            old=left+round((k-left)*(j-i)/(target-1)) if inside else k if k<left else k-changed
            while pos<old:
                ok,original=cap.read()
                if not ok:raise RuntimeError('Source frames missing')
                pos+=1
            frame=original.copy()
            if inside:
                local=old-offset
                rel=k-left
                patch=decoded[CONTEXT+rel] if use_30_index else decoded[CONTEXT+round(rel*(inner-1)/(target-1))]
                base=frames[local]
                if level==1:
                    bm=mask_faces.measure(base,k/30,identity=False) if mask_faces is not None else {}
                    base_pts=bm['landmarks'][:,:2] if bm.get('faceFound') else points[local]
                    if align_faces is not None:
                        pm=align_faces.measure(patch,k/30.0,identity=False)
                        if pm.get('faceFound'):
                            anc=[33,263,1,168,234,454]
                            src_p=pm['landmarks'][anc,:2].astype(np.float32)
                            dst_p=base_pts[anc,:2].astype(np.float32)
                            M,_=cv2.estimateAffinePartial2D(src_p,dst_p,method=cv2.LMEDS)
                            if M is not None:
                                patch=cv2.warpAffine(patch,M,(w,h),flags=cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE)
                    edge_n=min(12,max(4,target//5))
                    dist=min(rel+1,right+changed-k+1)
                    ramp=0.5-0.5*math.cos(math.pi*min(1.0,dist/float(edge_n)))
                    m=np.clip(jaw_mask(base.shape,base_pts/[w,h])*np.float32(ramp),0.0,1.0)
                    patch=blend(base,patch,m)
                else:
                    def matte(image):return seg.process(cv2.cvtColor(image,cv2.COLOR_BGR2RGB)).segmentation_mask.copy()
                    mask=np.maximum(matte(base),matte(patch))
                    mask=cv2.GaussianBlur(np.clip((mask-.1)/.8,0,1),(0,0),2)[...,None]
                    edge_n=min(14,max(4,target//5))
                    dist=min(rel+1,right+changed-k+1)
                    tw=0.5-0.5*math.cos(math.pi*min(1.0,dist/float(edge_n)))
                    mask=mask*tw
                    patch=np.uint8(np.rint(base*(1-mask)+patch*mask))
                frame[y:y+h,x:x+w]=patch
            enc.stdin.write(frame.tobytes())
        finally:
          if align_faces is not None:align_faces.close()
          if mask_faces is not None:mask_faces.close()
        cap.release()
        enc.stdin.close()
        if enc.wait():raise RuntimeError('Output encode failed')
    os.environ['CUDA_VISIBLE_DEVICES']=''
    try:
        qa=inspect(result,work/'qa',rect,[left/30,(right+changed+1)/30],mouth=level==1)
    finally:
        if prev_cuda is None:os.environ.pop('CUDA_VISIBLE_DEVICES',None)
        else:os.environ['CUDA_VISIBLE_DEVICES']=prev_cuda
    if not qa['passed']:raise RuntimeError('Avatar QA failed: '+str(qa['flags']))
    output=Path(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(result,output)
    return dict(tier=level,render=render,qa=qa,frames=count+changed,startFrame=left,endFrame=right+changed)
