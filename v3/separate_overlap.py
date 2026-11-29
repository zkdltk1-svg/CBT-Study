"""Split spatially overlapping answer and following question into review crops."""
from v3.source_files import resolve_source
import argparse
import json
from pathlib import Path

from PIL import Image
import cv2
import numpy as np

from v3.ownership import fragment
from v3.visual import read_image


def edge_only_fragment(image):
    """Identify a continuation containing only clipped ink at the crop edge.

    This suggests removal for visual review; it cannot establish ownership.
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    count, _, stats, _ = cv2.connectedComponentsWithStats((gray < 160).astype(np.uint8), 8)
    components = [s for s in stats[1:count] if s[4] >= 3]
    height, width = gray.shape
    return bool(components) and all(x <= 1 or y <= 1 or x + w >= width - 1 or y + h >= height - 1
                                    for x, y, w, h, _ in components)


def complete_marker_top(image, box, number, split):
    """Extend only a clipped, isolated small marker above an observed number."""
    h,w=image.shape[:2];nx,ny,nr,nb=number;size=(nb-ny)*h
    left=max(0,round((nx-(nr-nx)*.4)*w));right=min(w,round((nr+(nr-nx)*.4)*w))
    top=max(0,round(box[1]*h-size*.6));bottom=round(split*h)
    if bottom<=top or right<=left:return box[1]
    gray=cv2.cvtColor(image[top:bottom,left:right],cv2.COLOR_BGR2GRAY)
    _,_,stats,_=cv2.connectedComponentsWithStats((gray<175).astype('uint8'),8)
    cut=box[1]*h-top;number_width=(nr-nx)*w
    candidates=[s for s in stats[1:] if s[0]>1 and s[0]+s[2]<gray.shape[1]-1
                and s[1]>1 and s[1]<cut<s[1]+s[3]
                and .4*number_width<=s[2]<=2*number_width and .2*size<=s[3]<=size
                and s[4]>=20 and abs(left+s[0]+s[2]/2-(nx+nr)*w/2)<number_width*.7]
    if len(candidates)!=1:return box[1]
    return min(box[1],max(0,top+int(candidates[0][1])-2)/h)


def separate(source, ownership, output):
    source, output = source.resolve(), output.resolve()
    if output.exists() or source == output or source in output.parents:
        raise ValueError('output exists or is inside source')
    data = json.loads(ownership.read_text(encoding='utf8'))
    output.mkdir(parents=True)
    (output/'review-crops').mkdir()
    changed = []

    def crop(area, tag, page, number, index):
        path = (resolve_source(source, area['source'])).resolve()
        if source not in path.parents:
            raise ValueError('source path escapes input')
        with Image.open(path) as im:
            w,h=im.size
            pixels=[round(v*(w if i%2==0 else h)) for i,v in enumerate(area['box'])]
            name=f'p{page:05}-q{number:02}-{tag}-{index}.png'
            im.crop(tuple(pixels)).save(output/'review-crops'/name)
        area.update(originalPixelBox=pixels, reviewCrop='review-crops/'+name)
        return area

    for previous, following in zip(data['questions'], data['questions'][1:]):
        if (len(previous['answer_region']) != 1 or not previous['solution_regions']
                or not following['question_regions']):
            continue
        ans=previous['answer_region'][0]
        sol=previous['solution_regions'][-1]
        question=following['question_regions'][0]
        if (ans['page'] != following['page'] or sol['page'] != following['page']
                or ans['source'] != question['source'] or sol['source'] != ans['source']
                or abs(sol['box'][0]-question['box'][0]) > .05):
            continue
        sx0, sy0, sx1, sy1=sol['box']
        qx0,qy0,qx1,qy1=question['box']
        ax0,ay0,ax1,ay1=ans['box']
        number=following['validation_evidence']['numberBox']
        if not (qy0 < ay1 and ay0 < sy1 and sy0 < ay0
                and qx0 < number[0] < number[2] < ax0 < qx1
                and ay1 < number[1] and ay1-qy0 < .02):
            continue
        # Preserve the answer as a separate source crop. The question's top
        # band ends left of the answer; lower rows retain the full width.
        sol_end=max(sy0,ay0-.003)
        # End the first fragment at the number's top, so the complete star
        # row is kept together instead of being split between image arrays.
        split=number[1]-.00125
        xcut=ax0-.003
        if sol_end <= sy0 or split <= qy0 or split >= qy1 or xcut <= number[2]:
            continue
        with Image.open(resolve_source(source, question['source'])) as im:
            native_image = np.asarray(im.convert('RGB'))
        complete_top=complete_marker_top(native_image,question['box'],number,split)
        if complete_top<qy0:
            following.setdefault('recoveryHistory',[]).append(dict(stage='question-marker-top',source=question['source'],
                page=question['page'],before=qy0,after=complete_top,reason='isolated-marker-crosses-old-top; complete-component-before-number',status='REVIEW'))
            qy0=complete_top
        oldsol=sol.copy()
        oldsol['box']=[sx0,sy0,sx1,sol_end]
        oldsol['evidence']+='; split-before-answer-band'
        answer=fragment(ans['page'],ans['source'],[max(sx0,ax0-.005),max(sy0,ay0-.003),sx1,min(sy1,ay1+.003)],
                        'answer', 'separate-answer-band-before-next-question')
        top=fragment(following['page'],question['source'],[qx0,qy0,xcut,split],
                     'question-and-choices', 'top-band-left-of-previous-answer')
        rest=fragment(following['page'],question['source'],[qx0,split,qx1,qy1],
                      'question-and-choices-continuation', 'remaining-band-after-previous-answer')
        previous['solution_regions'][-1:]=[crop(oldsol,'solution',previous['page'],previous['number'],0),
                                             crop(answer,'answer',previous['page'],previous['number'],1)]
        following['question_regions']=[crop(top,'question',following['page'],following['number'],0),
                                       crop(rest,'question',following['page'],following['number'],1),
                                       *following['question_regions'][1:]]
        for q in (previous,following):
            q['issues'].append('overlap-split-content-and-order-unverified')
            q['validation_status']='REVIEW'
        changed.append([previous['page'],previous['number'],following['number']])
    edge_only = []
    for q in data['questions']:
        regions = q['question_regions']
        for index in range(len(regions) - 1, 0, -1):
            area = regions[index]
            path = (resolve_source(source, area['source'])).resolve()
            if source not in path.parents:
                raise ValueError('source path escapes input')
            image = read_image(path)
            h, w = image.shape[:2]
            x0, y0, x1, y1 = [round(v * (w if i % 2 == 0 else h)) for i, v in enumerate(area['box'])]
            if x1 > x0 and y1 > y0 and edge_only_fragment(image[y0:y1, x0:x1]):
                edge_only.append(dict(page=q['page'], number=q['number'], region=area,
                                      reason='continuation-contains-only-edge-components'))
                del regions[index]
                q['issues'].append('edge-only-continuation-removed-unverified')
                q['validation_status'] = 'REVIEW'
    data['overlapSeparation']={'changed':changed,'edgeOnlyCandidates':edge_only,'status':'REVIEW'}
    (output/'ownership.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    return data['overlapSeparation']


def main():
    p=argparse.ArgumentParser()
    for name in ('source','ownership','output'):
        p.add_argument(name,type=Path)
    a=p.parse_args()
    print(json.dumps(separate(a.source,a.ownership,a.output)))


if __name__=='__main__':
    main()
