"""Concrete exported-image diagnostics, distinct from content approval."""
from collections import Counter
import hashlib

import cv2
import numpy as np
from PIL import Image, UnidentifiedImageError


def fragment_context(question,field,index,size):
    regions=question[field]
    area=regions[index]
    if field!='question_regions' or index+1>=len(regions):return None
    following=regions[index+1]
    number=question.get('validation_evidence',{}).get('numberBox')
    if not number or following['source']!=area['source'] or area['page']!=question['page']:return None
    pixels=lambda box:[round(v*size[i%2]) for i,v in enumerate(box)]
    return dict(evidence=area.get('evidence'),box=pixels(area['box']),
                following=pixels(following['box']),number=pixels(number))


def inspect_image(image,context=None):
    original_size=image.size
    image=image.convert('L');image.thumbnail((800,1000))
    gray=np.asarray(image);mask=(gray<190).astype('uint8')
    ink=float(mask.mean()) if mask.size else 0
    _,_,stats,_=cv2.connectedComponentsWithStats(mask,8)
    useful=sum(1 for x,y,w,h,a in stats[1:] if a>=4 and w>1 and h>1)
    codes=[]
    if not mask.size or ink<.0001:codes.append('blank-image')
    elif ink<.001 or useful<2:codes.append('sparse-or-edge-only-image')
    assessment=None
    if codes==['sparse-or-edge-only-image'] and context and context.get('evidence')=='top-band-left-of-previous-answer':
        l,t,r,b=context['box'];nl,nt,nr,nb=context['number'];fl,ft,fr,fb=context['following']
        connected=(abs(ft-b)<=2 and fl==l and fr>=r and ft<=nt<nb<fb and l<nl<nr<r and 0<=nt-b<=6)
        sx=gray.shape[1]/original_size[0];sy=gray.shape[0]/original_size[1]
        width=(nr-nl)*sx;center=((nl+nr)/2-l)*sx
        # Bottom-edge ink is retained in the contiguous following body crop;
        # top/side-edge-only ink has no such completeness evidence.
        marks=[s for s in stats[1:] if s[4]>=4 and s[0]>1 and s[1]>=1
               and s[0]+s[2]<gray.shape[1]-1
               and .4*width<=s[2]<=2*width and s[3]>=gray.shape[0]*.25
               and abs(s[0]+s[2]/2-center)<width*.7]
        if connected and marks and sum(s[4] for s in marks)>=int(mask.sum())*.8:
            codes=[];assessment='supported-question-marker-band-with-contiguous-number-body'
    return dict(inkFraction=round(ink,6),usefulComponents=useful,warnings=codes,
                contextAssessment=assessment,
                meaning='pixel-content screening only; semantics not verified')


def inspect_manifest(base, payload):
    base=base.resolve();counts=Counter()
    for q in payload['questions']:
        warnings=[]
        for field in ('questionImages','solutionImages'):
            if not q[field]:
                warnings.append(dict(code='question-image-not-generated' if field=='questionImages' else
                    'solution-image-not-generated',stage='export-validation',field=field,
                    reason='no export entry; missing explanation is not presumed intentional'))
            for i,entry in enumerate(q[field]):
                event=dict(stage='export-validation',field=field,part=i,path=entry['path'],
                           page=entry.get('page'),source=entry.get('source'),pixelBox=entry.get('pixelBox'))
                path=(base/entry['path']).resolve()
                if base not in path.parents:
                    warnings.append(dict(event,code='image-path-outside-bank'));continue
                if not path.is_file():
                    warnings.append(dict(event,code='image-file-missing'));continue
                if hashlib.sha256(path.read_bytes()).hexdigest()!=entry.get('sha256'):
                    warnings.append(dict(event,code='image-hash-mismatch'))
                try:
                    with Image.open(path) as im:
                        im.load();screen=inspect_image(im,entry.get('fragmentContext'))
                        entry['contentScreen']=screen
                        warnings.extend(dict(event,code=code) for code in screen['warnings'])
                except (OSError,ValueError,UnidentifiedImageError):
                    warnings.append(dict(event,code='image-decode-failed'))
        q['artifactWarnings']=warnings
        # Code counts are concrete diagnostics, never the default REVIEW label.
        counts.update(w['code'] for w in warnings+q.get('qualityWarnings',[]))
    payload['artifactValidation']=dict(warningCounts=dict(sorted(counts.items())),
        warnings=sum(counts.values()),contentApproval=False)
    return payload['artifactValidation']
