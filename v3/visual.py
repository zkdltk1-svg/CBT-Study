"""Experimental source-template detector for the registered written-exam book.

All output is review-only; template proximity is not a correctness guarantee.
"""
from v3.source_files import resolve_source
from v3.source_files import image_files, refresh_sources
import argparse
import json
import os
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw
from v3.survey import layout, natural

# Coordinates below identify visually inspected source samples on 1113x1600
# analysis images. They define training assets, not page-specific detection rules.
TRAINING = {
    '0': ('210253.jpg',[79,181,14,28]), '9': ('210253.jpg',[97,181,15,28]),
    '1': ('210253.jpg',[573,1363,10,28]), '3': ('210253.jpg',[590,1363,14,28]),
    '2': ('210258.jpg',[109,175,14,27]), '4': ('210258.jpg',[126,175,16,27]),
    '5': ('210258.jpg',[124,815,14,28]), '6': ('210258.jpg',[613,430,15,28]),
    '7': ('210258.jpg',[610,1158,15,28]), '8': ('210256.jpg',[140,176,14,28]),
}


def read_image(path):
    arr=cv2.imdecode(np.fromfile(str(path),dtype=np.uint8),cv2.IMREAD_COLOR)
    if arr is None: raise ValueError(f'Cannot read image: {path}')
    h,w=arr.shape[:2]; return cv2.resize(arr,(round(w*1600/h),1600))


def feature(mask):
    return cv2.resize(mask.astype(np.float32),(20,32),interpolation=cv2.INTER_AREA)


def build_templates(source,out):
    if out.exists(): raise ValueError('template directory already exists')
    out.mkdir(parents=True); entries=[]
    for value,(filename,box) in TRAINING.items():
        image=read_image(resolve_source(source, filename)); x,y,w,h=box; crop=image[y:y+h,x:x+w]
        name=f'digit-{value}.png'; cv2.imencode('.png',crop)[1].tofile(str(out/name))
        with Image.open(resolve_source(source, filename)) as original: ow,oh=original.size
        entries.append(dict(kind='question-digit',value=value,sourceFile=filename,
            analysisBox=[x,y,x+w,y+h], sourceBox=[round(x*ow/image.shape[1]),round(y*oh/1600),round((x+w)*ow/image.shape[1]),round((y+h)*oh/1600)],
            sourceSize=[ow,oh],size=[w,h],preprocessing='height 1600; grayscale threshold 150',
            status='visually-confirmed-training',file=name))
    (out/'manifest.json').write_text(json.dumps(dict(version=1,active=False,templates=entries,
        trainingPages=sorted({e['sourceFile'] for e in entries}),validation='not independently evaluated'),ensure_ascii=False,indent=2),encoding='utf8')
    return entries


def load_templates(folder):
    spec=json.loads((folder/'manifest.json').read_text(encoding='utf8')); result={}
    for t in spec['templates']:
        image=read_gray(folder/t['file']); result[t['value']]=feature(image<150)
    if set(result)!=set('0123456789'): raise ValueError('incomplete digit training set')
    return result


def build_marker_templates(source,out):
    """Source crops manually checked against 210256.jpg and 210253.jpg."""
    if out.exists(): raise ValueError('template directory already exists')
    out.mkdir(parents=True)
    # Coordinates are training examples at 1600px analysis height.
    examples=[('explanation','210256.jpg',[133,369,160,395]),
              ('answer-label','210256.jpg',[516,819,535,837]),
              ('answer-3','210256.jpg',[539,819,557,837]),
              ('answer-4','210253.jpg',[503,702,521,720]),
              ('answer-1','210253.jpg',[503,1144,521,1162]),
              ('answer-2','210256.jpg',[536,1409,554,1427]),
              ('choice-1','210256.jpg',[171,243,191,263]),
              ('choice-2','210256.jpg',[171,275,191,295]),
              ('choice-3','210256.jpg',[171,307,191,327]),
              ('choice-4','210256.jpg',[171,339,191,359]),
              ('subject-heading','210256.jpg',[603,721,1046,787]),
              ('explanation-background','210256.jpg',[172,380,556,413])]
    entries=[]
    for kind,filename,(x,y,r,b) in examples:
        image=read_image(resolve_source(source, filename)); crop=image[y:b,x:r]
        cv2.imencode('.png',crop)[1].tofile(str(out/(kind+'.png')))
        with Image.open(resolve_source(source, filename)) as original: ow,oh=original.size
        entries.append(dict(kind=kind,file=kind+'.png',sourceFile=filename,
            analysisBox=[x,y,r,b],sourceBox=[round(x*ow/image.shape[1]),round(y*oh/1600),round(r*ow/image.shape[1]),round(b*oh/1600)],
            sourceSize=[ow,oh],size=[r-x,b-y],preprocessing='height 1600, grayscale for matching',status='visually-confirmed-training'))
    (out/'manifest.json').write_text(json.dumps(dict(version=1,active=False,templates=entries,
        validation='not independently evaluated'),ensure_ascii=False,indent=2),encoding='utf8')


def template_hits(gray, template, threshold, scales=(.92,1.,1.08)):
    hits=[]; h,w=gray.shape
    for scale in scales:
        patch=cv2.resize(template,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
        ph,pw=patch.shape
        if ph>=h or pw>=w: continue
        score=cv2.matchTemplate(gray,patch,cv2.TM_CCOEFF_NORMED)
        # All matches are candidates; class confidence is checked separately.
        for _ in range(200):
            _,v,_,(x,y)=cv2.minMaxLoc(score)
            if v<threshold: break
            hits.append(dict(box=[x,y,x+pw,y+ph],score=float(v)))
            cv2.rectangle(score,(max(0,x-pw//2),max(0,y-ph//2)),(min(score.shape[1]-1,x+pw//2),min(score.shape[0]-1,y+ph//2)),0,-1)
    selected=[]
    for hit in sorted(hits,key=lambda v:v['score'],reverse=True):
        x,y,_,_=hit['box']
        if not any(abs(x-z['box'][0])<8 and abs(y-z['box'][1])<8 for z in selected): selected.append(hit)
    return selected


def detect_regions(image,numbers,markers):
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY); h,w=gray.shape
    page_layout=layout(Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB)))
    gutter=page_layout['gutter'] if page_layout['columns']==2 else .5
    labels=template_hits(gray,read_gray(markers/'explanation.png'),.75)
    answer_labels=template_hits(gray,read_gray(markers/'answer-label.png'),.75)
    itemlist=[]
    for i,n in enumerate(numbers):
        col=n['col']; x0,x1=(0,gutter) if col==0 else (gutter,1)
        later=[q for q in numbers[i+1:] if q['col']==col]
        end=later[0]['box'][1] if later else .94
        top=n['box'][1]; matches=[m for m in labels if x0<=m['box'][0]/w<x1 and top+.02<m['box'][1]/h<end]
        matches.sort(key=lambda m:m['box'][1]); label=matches[0] if matches else None
        split=label['box'][1]/h if label else None
        # An unresolved split must not be used as a question image.
        answers=[]
        for m in answer_labels:
            x,y,r,b=m['box']
            if not (split is not None and x0<=x/w<x1 and split<y/h<end): continue
            region=gray[max(0,y-4):min(h,b+4),r:min(w,r+30)]
            if region.size==0: continue
            choices=[]
            for value in range(1,5):
                patch=read_gray(markers/f'answer-{value}.png')
                if region.shape[0]<patch.shape[0] or region.shape[1]<patch.shape[1]: continue
                matches2=cv2.matchTemplate(region,patch,cv2.TM_CCOEFF_NORMED)
                _,v,_,_=cv2.minMaxLoc(matches2);choices.append((float(v),value))
            choices.sort(reverse=True)
            answers.append(dict(labelBox=[x/w,y/h,r/w,b/h],value=choices[0][1] if choices else None,
                score=round(choices[0][0],4) if choices else None,
                margin=round(choices[0][0]-choices[1][0],4) if len(choices)>1 else None,
                verified=False))
        itemlist.append(dict(number=n['number'],col=col,numberBox=n['box'],
            questionCandidate=[x0,top,x1,split] if split else None,
            explanationCandidate=[x0,split,x1,end] if split else None,
            explanationMarkerScore=round(label['score'],4) if label else None,
            answerCandidates=answers,status='review',
            reasons=['boundary-unverified','answer-unverified','continuation-unverified']+
                    (['column-layout-uncertain'] if page_layout['columns']!=2 else [])+
                    (['answer-conflict'] if len({a['value'] for a in answers})>1 else [])))
    return itemlist


class ContinuationTracker:
    """Track unresolved transitions; do not infer ownership across boundaries."""
    def __init__(self): self.state='SEEK_QUESTION'; self.pending=None
    def advance(self, page, items):
        events=[]
        if self.pending:
            events.append(dict(state='REVIEW_REQUIRED',type='continuation-unresolved',
                fromPage=self.pending['page'],fromNumber=self.pending['number'],toPage=page))
            self.pending=None
        for item in items:
            self.state='QUESTION_BODY'
            if item['explanationCandidate']: self.state='EXPLANATION'
            if item['answerCandidates']: self.state='ANSWER'
            # Ending a column does not establish whether the content continues.
            self.state='REVIEW_REQUIRED'
        if items:
            self.pending=dict(page=page,number=items[-1]['number'])
            self.state='CONTINUATION'
        return events


def sequence_findings(numbers):
    values=[n['number'] for n in numbers]; findings=[]
    for a,b in zip(values,values[1:]):
        if b>a+1: findings.append(dict(type='possible-gap',between=[a,b],missing=list(range(a+1,b)),status='review'))
        if b==a: findings.append(dict(type='possible-duplicate',number=a,status='review'))
    return findings


def read_gray(path):
    a=cv2.imdecode(np.fromfile(str(path),dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
    if a is None: raise ValueError(f'Cannot read template: {path}')
    return a


def detect_numbers(image,templates,max_error=.135,search_windows=None,threshold=150):
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY); mask=(gray<threshold).astype('uint8')
    _,labels,stats,_=cv2.connectedComponentsWithStats(mask,8)
    h,w=mask.shape; info=layout(Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB)))
    gutter=info['gutter'] if info['columns']==2 else .5
    glyphs=[]
    for idx,(x,y,ww,hh,area) in enumerate(stats[1:],1):
        if search_windows is not None and not any(
                l <= (x+ww/2)/w <= r and t <= (y+hh/2)/h <= b
                for l,t,r,b in search_windows):
            continue
        if not (.08*h<y<.94*h and 23<=hh<=34 and 5<=ww<=20 and area>=90): continue
        col=0 if x/w<gutter else 1; left=0 if col==0 else gutter; right=gutter if col==0 else 1
        rel=(x/w-left)/(right-left)
        if not .035<rel<.31: continue
        f=feature(labels[y:y+hh,x:x+ww]==idx)
        scores=sorted(((float(np.mean((f-t)**2)),k) for k,t in templates.items()))
        if scores[0][0]>max_error: continue
        glyphs.append(dict(x=int(x),y=int(y),w=int(ww),h=int(hh),value=scores[0][1],
                           error=round(scores[0][0],4),margin=round(scores[1][0]-scores[0][0],4),col=col))
    candidates=[]
    for a in glyphs:
        for b in glyphs:
            gap=b['x']-(a['x']+a['w'])
            if a['col']!=b['col'] or not 0<=gap<=10 or abs(a['y']-b['y'])>3: continue
            num=int(a['value']+b['value'])
            if not 1<=num<=80: continue
            candidates.append(dict(number=num,col=a['col'],box=[a['x']/w,min(a['y'],b['y'])/h,
                 (b['x']+b['w'])/w,max(a['y']+a['h'],b['y']+b['h'])/h],glyphs=[a,b],status='review'))
    return sorted(candidates,key=lambda q:(q['col'],q['box'][1]))


def retry_gaps(image,templates,numbers):
    """Return visually supported extra candidates only; never fabricate a number."""
    gaps=sequence_findings(numbers)
    missing={n for finding in gaps if finding['type']=='possible-gap' for n in finding['missing']}
    if not missing: return numbers
    recovered=[]
    for q in detect_numbers(image,templates,max_error=.17):
        if q['number'] not in missing: continue
        for left,right in zip(numbers,numbers[1:]):
            key=lambda v:(v['col'],v['box'][1])
            if left['number']<q['number']<right['number'] and key(left)<key(q)<key(right):
                q['retry']='relaxed-visual-gap-candidate';q['status']='review';recovered.append(q);break
    return sorted(numbers+recovered,key=lambda q:(q['col'],q['box'][1]))


def run(source,templates,out,start,count,markers=None,gap_retry=False):
    if out.exists(): raise ValueError('output directory already exists')
    source=source.resolve();refresh_sources()
    out.mkdir(parents=True); files=image_files(source)
    if start<1 or count<1 or start>len(files): raise ValueError('invalid page range')
    detector=load_templates(templates); result=[]; started=time.perf_counter(); cpu_started=time.process_time(); tracker=ContinuationTracker()
    try:
        import psutil
        process=psutil.Process(os.getpid()); peak_rss=process.memory_info().rss
    except ImportError:
        process=None; peak_rss=None
    for index in range(start-1,min(start-1+count,len(files))):
        path=files[index]; image=read_image(path); found=detect_numbers(image,detector)
        if gap_retry: found=retry_gaps(image,detector,found)
        regions=detect_regions(image,found,markers) if markers else []
        rgb=cv2.cvtColor(image,cv2.COLOR_BGR2RGB); pic=Image.fromarray(rgb); draw=ImageDraw.Draw(pic)
        w,h=pic.size
        for item in found:
            x,y,r,b=item['box']; draw.rectangle((x*w,y*h,r*w,b*h),outline='red',width=3)
            draw.text((x*w,y*h-15),str(item['number']),fill='red')
        for item in regions:
            for field,color in [('questionCandidate','orange'),('explanationCandidate','lime')]:
                if item[field]:
                    x,y,r,b=item[field];draw.rectangle((x*w,y*h,r*w,b*h),outline=color,width=2)
        pic.save(out/f'debug-{index+1:05}.png');pic.close()
        events=tracker.advance(index+1,regions) if markers else []
        result.append(dict(index=index+1,file=path.relative_to(source).as_posix(),numbers=found,regions=regions,
                           sequenceFindings=sequence_findings(found),continuationFindings=events))
        if process: peak_rss=max(peak_rss,process.memory_info().rss)
        print(index+1,path.name,[q['number'] for q in found],flush=True)
    elapsed=time.perf_counter()-started
    report=dict(pages=result,elapsedSeconds=round(elapsed,3),cpuSeconds=round(time.process_time()-cpu_started,3),
        sampledPeakRssBytes=peak_rss,gpuUsed=False,
        approved=0,gapRetry=gap_retry,warning='experimental candidates only; no regions or answer verification')
    (out/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    return report


def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='cmd',required=True)
    b=sub.add_parser('templates');b.add_argument('source',type=Path);b.add_argument('out',type=Path)
    m=sub.add_parser('markers');m.add_argument('source',type=Path);m.add_argument('out',type=Path)
    d=sub.add_parser('detect');d.add_argument('source',type=Path);d.add_argument('templates',type=Path);d.add_argument('out',type=Path);d.add_argument('--start',type=int,default=322);d.add_argument('--count',type=int,default=15);d.add_argument('--markers',type=Path);d.add_argument('--gap-retry',action='store_true')
    a=p.parse_args()
    if a.cmd=='templates': build_templates(a.source,a.out)
    elif a.cmd=='markers': build_marker_templates(a.source,a.out)
    else: run(a.source,a.templates,a.out,a.start,a.count,a.markers,a.gap_retry)


if __name__=='__main__': main()
