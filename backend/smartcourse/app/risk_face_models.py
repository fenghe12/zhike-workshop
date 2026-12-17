"""Actual MediaPipe CPU face measurements and SFace identity embeddings."""
from pathlib import Path
import cv2
import numpy as np


class RiskFaceModels:
    def __init__(self,model_dir):
        import mediapipe as mp
        from mediapipe.tasks import python
        from mediapipe.tasks.python import vision
        self.mp=mp;self.vision=vision;root=Path(model_dir)
        self.detector=vision.FaceDetector.create_from_options(vision.FaceDetectorOptions(
            base_options=python.BaseOptions(model_asset_path=str(root/'face_detector.tflite'),delegate=python.BaseOptions.Delegate.CPU),
            min_detection_confidence=.3))
        self.landmarker=vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=python.BaseOptions(model_asset_path=str(root/'face_landmarker.task'),delegate=python.BaseOptions.Delegate.CPU),
            running_mode=vision.RunningMode.VIDEO,output_face_blendshapes=True,
            output_facial_transformation_matrixes=True,num_faces=1,min_face_detection_confidence=.3,min_face_presence_confidence=.3))
        self.identity=cv2.FaceRecognizerSF_create(str(root/'face_recognition_sface_2021dec.onnx'),'',cv2.dnn.DNN_BACKEND_OPENCV,cv2.dnn.DNN_TARGET_CPU)
        self.last_box=None

    def close(self):self.detector.close();self.landmarker.close()

    def _image(self,frame):
        return self.mp.Image(image_format=self.mp.ImageFormat.SRGB,data=np.ascontiguousarray(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)))

    def locate(self,frame,region=None):
        height,width=frame.shape[:2]
        if region is None:rx,ry,rw,rh=0,0,width,height
        else:rx,ry,rw,rh=map(int,region)
        if min(rw,rh)<32 or rx<0 or ry<0 or rx+rw>width or ry+rh>height:raise ValueError('Face search region is outside the decoded frame')
        # A fixed multiscale search uses the same detector on every tile; small avatar faces remain visible to the model.
        tiles=[(rx,ry,rw,rh)]
        tilew,tileh=round(rw*.5),round(rh*.5)
        for u in (0,.25,.5):
            for v in (0,.25,.5):tiles.append((rx+round(rw*u),ry+round(rh*v),tilew,tileh))
        boxes=[]
        for x,y,w,h in tiles:
            result=self.detector.detect(self._image(frame[y:y+h,x:x+w]))
            for detection in result.detections:
                box=detection.bounding_box
                boxes.append([x+box.origin_x,y+box.origin_y,box.width,box.height,float(detection.categories[0].score)])
        if not boxes:return None
        if self.last_box is None:chosen=max(boxes,key=lambda row:row[2]*row[3]*row[4])
        else:
            cx,cy=self.last_box[0]+self.last_box[2]/2,self.last_box[1]+self.last_box[3]/2
            chosen=min(boxes,key=lambda b:((b[0]+b[2]/2-cx)**2+(b[1]+b[3]/2-cy)**2)/(b[2]*b[3]))
        self.last_box=chosen[:4];return chosen

    def measure(self,frame,time_sec,region=None,detect=True,identity=True):
        height,width=frame.shape[:2]
        box=self.locate(frame,region) if detect or self.last_box is None else self.last_box
        if box is None:return {'timeSec':time_sec,'faceFound':False,'reason':'mediapipe_face_not_detected'}
        bx,by,bw,bh=box[:4];size=round(max(bw,bh)*1.6)
        x=max(0,min(width-size,round(bx+bw/2-size/2)));y=max(0,min(height-size,round(by+bh/2-size/2)))
        crop=frame[y:y+size,x:x+size]
        result=self.landmarker.detect_for_video(self._image(crop),round(time_sec*1000))
        if not result.face_landmarks:return {'timeSec':time_sec,'faceFound':False,'reason':'mediapipe_landmarks_unavailable','faceBox':list(map(float,box[:4]))}
        points=np.asarray([[point.x*size+x,point.y*size+y,point.z*size] for point in result.face_landmarks[0]],dtype=np.float32)
        blends={item.category_name:float(item.score) for item in result.face_blendshapes[0]}
        if len(points)!=478 or len(blends)!=52:raise RuntimeError('FaceLandmarker did not return the required 478/52 native outputs')
        lab=cv2.cvtColor(crop.astype(np.float32)/255,cv2.COLOR_BGR2LAB)
        mean_lab=lab[round(size*.2):round(size*.85),round(size*.2):round(size*.8)].mean(axis=(0,1))
        record={'timeSec':time_sec,'faceFound':True,'faceBox':[float(bx),float(by),float(bw),float(bh)],
                'cropBox':[x,y,size,size],'landmarks':points,'blendshapes':blends,'meanLab':mean_lab,'embedding':None}
        if identity:
            eyes=sorted([points[[33,133],:2].mean(axis=0),points[[263,362],:2].mean(axis=0)],key=lambda p:p[0])
            mouth=sorted([points[61,:2],points[291,:2]],key=lambda p:p[0])
            detection=np.asarray([bx,by,bw,bh,*eyes[0],*eyes[1],*points[1,:2],*mouth[0],*mouth[1],1],dtype=np.float32)
            aligned=self.identity.alignCrop(frame,detection);vector=self.identity.feature(aligned).reshape(-1).astype(np.float32)
            norm=float(np.linalg.norm(vector))
            if not np.isfinite(norm) or norm==0:raise RuntimeError('Actual SFace embedding is invalid')
            record['embedding']=vector/norm
        return record
