"""Independent contour-change review for a stable open hand. It does not infer finger count from 21 landmarks."""
import cv2
import numpy as np

class HandContour:
    def __init__(self):
        self.references={}

    def measure(self,frame,hand):
        h,w=frame.shape[:2]
        p=np.asarray(hand['landmarks'],np.float32)[:,:2]*[w,h]
        scale=float(np.linalg.norm(p[9]-p[0]))
        if scale<35:return {'measurable':False,'reason':'insufficient_resolution'}
        palm=p[[0,5,9,13,17]].astype(np.float32)
        key=hand['side']
        ref=self.references.get(key)
        if ref is None:
            self.references[key]=(frame.copy(),p,palm)
            return {'measurable':False,'reason':'reference'}
        first,base,src=ref
        mat,_=cv2.estimateAffinePartial2D(palm,src,method=cv2.LMEDS)
        if mat is None:return {'measurable':False,'reason':'indeterminate_pose'}
        mapped=cv2.transform(p[None].astype('float32'),mat)[0]
        span=np.linalg.norm(base[9]-base[0])
        if np.median(np.linalg.norm(mapped[[5,9,13,17]]-src[1:],axis=1))>.15*span:
            return {'measurable':False,'reason':'pose_changed'}
        # Subpixel registration on the central palm, independent of distal landmarks.
        center=np.rint(src.mean(0)).astype(int);r=round(span*.32)
        if min(center)<r or center[0]+r>=w or center[1]+r>=h:return {'measurable':False,'reason':'truncated_palm'}
        x,y=center
        aligned=cv2.warpAffine(frame,mat,(w,h))
        def gray(im):return cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
        template=gray(first)[y-r:y+r,x-r:x+r]
        pad=round(span*.2)
        if x-r-pad>=0 and y-r-pad>=0 and x+r+pad<=w and y+r+pad<=h:
            corr=cv2.matchTemplate(gray(aligned)[y-r-pad:y+r+pad,x-r-pad:x+r+pad],template,cv2.TM_CCOEFF_NORMED)
            _,score,_,(dx,dy)=cv2.minMaxLoc(corr)
            if score<.65:return {'measurable':False,'reason':'reference_mismatch'}
            mat[:,2]+=[pad-dx,pad-dy];aligned=cv2.warpAffine(frame,mat,(w,h))
        # Exclude wrist, include the full finger fan beyond the two outer metacarpals.
        Y,X=np.mgrid[:h,:w];axis=(base[9]-base[0])/span
        longitudinal=((X-base[0,0])*axis[0]+(Y-base[0,1])*axis[1])/span
        side=((Y-base[0,1])*axis[0]-(X-base[0,0])*axis[1])/span
        fan=(longitudinal>.61)&(longitudinal<2.1)&(np.abs(side)<1.28)
        lab=cv2.cvtColor(first,cv2.COLOR_BGR2LAB).astype(float)
        ref_color=np.median(lab[y-r:y+r,x-r:x+r],axis=(0,1))
        def skin(img):
            delta=cv2.cvtColor(img,cv2.COLOR_BGR2LAB).astype(float)-ref_color
            return (np.abs(delta[:,:,0])<85)&(np.linalg.norm(delta[:,:,1:],axis=2)<30)
        initial=skin(first);current=skin(aligned)
        kernel=cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(5,5))
        extra=(current&~cv2.dilate(initial.astype('uint8'),kernel).astype(bool)&fan).astype('uint8')
        n,labels,stats,centers=cv2.connectedComponentsWithStats(extra)
        largest=max([int(row[-1]) for row in stats[1:]] or [0])/(span*span)
        clefts=[]
        for i,j in [(8,12),(12,16),(16,20)]:
            hull=cv2.convexHull(np.int32(base[[i-2,i,j,j-2]]))
            region=np.zeros((h,w),'uint8');cv2.fillConvexPoly(region,hull,1)
            space=region.astype(bool)&~initial
            if space.sum()>.01*span*span:clefts.append(float(current[space].mean()))
        return dict(measurable=True,addedArea=float(largest),cleftFill=clefts,
                    suspectedExtra=bool(largest>.08 and sum(f>.68 for f in clefts)<2),suspectedFusion=bool(sum(f>.68 for f in clefts)>=2))
