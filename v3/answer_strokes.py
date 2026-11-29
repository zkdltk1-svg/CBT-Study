"""Register the printed ring, then compare only the central numeral stroke."""
from v3.source_files import resolve_source
import cv2
import numpy as np
import json
from PIL import Image


def registered_ring(gray, size=None):
    contours,_=cv2.findContours((gray<190).astype('uint8'),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
    boxes=[cv2.boundingRect(c) for c in contours]
    low,high=(12,23) if size is None else (size*.65,size*1.45)
    boxes=[b for b in boxes if low<=b[2]<=high and low<=b[3]<=high and .8<b[2]/b[3]<1.2]
    if len(boxes)!=1:return None
    x,y,w,h=boxes[0]
    return cv2.resize(gray[y:y+h,x:x+w],(48,48),interpolation=cv2.INTER_CUBIC)


def stroke(gray, size=None):
    patch=registered_ring(gray,size)
    if patch is None:return None
    yy,xx=np.ogrid[:48,:48]
    inside=((xx-23.5)/17)**2+((yy-23.5)/20)**2<1
    mask=(patch<160)&inside
    _,labels,stats,centers=cv2.connectedComponentsWithStats(mask.astype('uint8'),8)
    components=[(i,s) for i,s in enumerate(stats[1:],1)
                if s[4]>=15 and 12<=centers[i][0]<=36 and 12<=centers[i][1]<=36]
    if not components:return None
    i,(x,y,w,h,area)=max(components,key=lambda c:c[1][4])
    if h<15 or area<35:return None
    ink=np.where(labels[y:y+h,x:x+w]==i,255-patch[y:y+h,x:x+w],0).astype('float32')
    return cv2.resize(ink,(16,24),interpolation=cv2.INTER_AREA)


def classify_stroke(image, answer, templates):
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY);h,w=gray.shape
    x,y,r,b=[round(v*(w if i%2==0 else h)) for i,v in enumerate(answer['box'])]
    candidate=stroke(gray[max(0,y-4):min(h,b+5),r:min(w,r+35)])
    refs=[stroke(t) for t in templates]
    if candidate is None or any(t is None for t in refs):return None
    scores=[float(np.corrcoef(candidate.ravel(),t.ravel())[0,1]) for t in refs]
    if not all(np.isfinite(scores)):return None
    order=sorted(range(4),key=lambda i:scores[i],reverse=True)
    return dict(value=order[0]+1,score=scores[order[0]],margin=scores[order[0]]-scores[order[1]],
                scores=scores,method='ring-registration-central-stroke',ringExcluded=True)


class NativeStrokes:
    """Use the existing training provenance at original resolution, not new labels."""
    def __init__(self, source, markers):
        self.source=source.resolve();self.templates=[];self.interiors=[]
        manifest=markers/'manifest.json'
        if not manifest.exists():return
        spec=json.loads(manifest.read_text(encoding='utf8'))['templates']
        for value in range(1,5):
            entry=next((t for t in spec if t['file']==f'answer-{value}.png'),None)
            if not entry:return
            path=(resolve_source(self.source, entry['sourceFile'])).resolve()
            if self.source not in path.parents:raise ValueError('training source escapes input')
            if not path.exists():return
            with Image.open(path) as im:
                if list(im.size)!=entry['sourceSize']:raise ValueError('training source dimensions changed')
                patch=np.array(im.convert('L').crop(entry['sourceBox']))
            self.templates.append(stroke(patch,patch.shape[0]))
            ring=registered_ring(patch,patch.shape[0])
            self.interiors.append(None if ring is None else ring[12:36,12:36].astype(float))

    def classify(self, answer):
        if len(self.templates)!=4 or any(t is None for t in self.templates):return None
        path=(resolve_source(self.source, answer['source'])).resolve()
        if self.source not in path.parents:raise ValueError('answer source escapes input')
        with Image.open(path) as im:
            w,h=im.size
            x,y,r,b=[round(v*(w if i%2==0 else h)) for i,v in enumerate(answer['box'])]
            size=b-y
            if size<=0:return None
            box=(r,max(0,y-int(size*.3)),min(w,r+int(size*2)),min(h,b+int(size*.3)))
            patch=np.array(im.convert('L').crop(box))
        candidate=stroke(patch,size)
        if candidate is None:return None
        scores=[float(np.corrcoef(candidate.ravel(),t.ravel())[0,1]) for t in self.templates]
        if not all(np.isfinite(scores)):return None
        order=sorted(range(4),key=lambda i:scores[i],reverse=True)
        ring=registered_ring(patch,size);interior=None
        if ring is not None and all(a is not None for a in self.interiors):
            gray_scores=[float(np.corrcoef(ring[12:36,12:36].ravel(),t.ravel())[0,1]) for t in self.interiors]
            if all(np.isfinite(gray_scores)):
                ranked=sorted(range(4),key=lambda i:gray_scores[i],reverse=True)
                interior=dict(value=ranked[0]+1,score=gray_scores[ranked[0]],
                    margin=gray_scores[ranked[0]]-gray_scores[ranked[1]],scores=gray_scores,
                    method='ring-aligned-native-gray-interior',independentEvidence=False)
        return dict(value=order[0]+1,score=scores[order[0]],margin=scores[order[0]]-scores[order[1]],
            scores=scores,method='native-source-and-existing-training-strokes',pixelBox=list(box),
            independentEvidence=False,ringExcluded=True,registeredInterior=interior)
