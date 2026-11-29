"""Conservative ownership graph and original-pixel review crops, not approval.

The input is a frozen V3 visual result and its continuation candidates. Outputs
remain REVIEW until independent boundary, choice, and ownership checks exist.
"""
from v3.source_files import resolve_source
import argparse
import collections
import json
import os
import time
from pathlib import Path

import cv2
from PIL import Image, ImageDraw
from v3.visual import read_image, read_gray, template_hits


def choices(image, box, markers):
    """Find visual choice-glyph candidates; these are not full choice regions."""
    h,w=image.shape[:2]; x,y,r,b=box
    x0,y0,x1,y1=round(x*w),round(y*h),round(r*w),round(b*h)
    gray=cv2.cvtColor(image[y0:y1,x0:x1],cv2.COLOR_BGR2GRAY)
    candidates=[]
    for value in range(1,5):
        for hit in template_hits(gray,read_gray(markers/f'choice-{value}.png'),.80):
            l,t,rr,bb=hit['box']
            candidates.append(dict(value=value,box=[(l+x0)/w,(t+y0)/h,(rr+x0)/w,(bb+y0)/h],score=round(hit['score'],4)))
    selected=[]
    for hit in sorted(candidates,key=lambda q:q['score'],reverse=True):
        x,y,_,_=hit['box']
        if not any(abs(x-z['box'][0])<.012 and abs(y-z['box'][1])<.009 for z in selected):selected.append(hit)
    return sorted(selected,key=lambda q:(q['box'][1],q['box'][0]))


def valid_box(box):
    return len(box)==4 and 0<=box[0]<box[2]<=1 and 0<=box[1]<box[3]<=1


def fragment(page,source,box,kind,evidence):
    if not valid_box(box): raise ValueError('invalid normalized geometry')
    return dict(page=page,source=source,box=box,kind=kind,evidence=evidence,status='candidate')


def assemble(page, image, markers, links, question_top_padding=0, answer_bottom_padding=.006):
    results=[]; warnings=[]
    gaps=page.get('sequenceFindings',[])
    risk_numbers={f['between'][0] for f in gaps if f['type']=='possible-gap'}
    for q in page['regions']:
        key=(page['index'],q['col'],q['number']); why=set(q['reasons'])
        question=[];choice_regions=[];solutions=[]; answer_regions=[]
        if q['number'] in risk_numbers: why.add('missing-number-may-contaminate')
        if q['questionCandidate']:
            question_box=q['questionCandidate'][:]
            question_box[1]=max(0,question_box[1]-question_top_padding)
            question.append(fragment(page['index'],page['file'],question_box,'question-and-choices','number-to-explanation-marker-with-top-padding' if question_top_padding else 'number-to-explanation-marker'))
            choice_regions=choices(image,q['questionCandidate'],markers)
        else: why.add('explanation-marker-missing')
        if {c['value'] for c in choice_regions}!={1,2,3,4}:why.add('four-choice-glyphs-unconfirmed')
        for a in q['answerCandidates']:
            if a['value'] is not None:
                answer_regions.append(dict(page=page['index'],source=page['file'],box=a['labelBox'],value=a['value'],
                    score=a['score'],margin=a['margin'],ownership='unverified',method='answer-label-and-glyph-template'))
        cross=links.get(key,[])
        for link in cross:
            a=link['answerCandidate'];box=link['area'][:]
            box[3]=min(box[3],a['box'][3]+answer_bottom_padding)
            if valid_box(box):
                solutions.append(fragment(link['toPage'],link['toFile'],box,'explanation-continuation',
                    'leading-area-with-answer-label; ownership-unverified'))
                answer_regions.append(dict(page=link['toPage'],source=link['toFile'],box=a['box'],value=a['value'],
                    score=a['score'],margin=a['margin'],ownership='unverified',method='leading-answer-candidate'))
        if q['explanationCandidate']:
            box=q['explanationCandidate'][:]
            local=[a for a in answer_regions if a['page']==page['index'] and a['source']==page['file']]
            # End at the last observed answer, not at the next question/title.
            if len(local)==1 and not cross:box[3]=min(box[3],local[0]['box'][3]+answer_bottom_padding)
            if valid_box(box):solutions.insert(0,fragment(page['index'],page['file'],box,'explanation',
                  'explanation-label-to-answer' if len(local)==1 and not cross else 'unresolved-explanation-end'))
        vals={a['value'] for a in answer_regions}
        if not answer_regions:
            why.add('answer-label-or-ownership-missing')
            if q['questionCandidate'] is None:why.add('answer-search-blocked-by-missing-explanation')
        elif len(vals)>1:why.add('answer-conflict')
        elif any(a['score'] is None or a['margin'] is None or a['score']<.8 or a['margin']<.1 for a in answer_regions):
            why.add('answer-glyph-ambiguous')
        # No candidate can self-certify completeness, leakage, or ownership.
        why.update(('four-choice-full-regions-unverified','diagram-and-formula-completeness-unverified',
                    'other-question-and-answer-leakage-unverified','ownership-unverified'))
        results.append(dict(number=q['number'],page=page['index'],col=q['col'],source=page['file'],
            question_regions=question,choice_regions=choice_regions,solution_regions=solutions,
            answer_region=answer_regions,answer=next(iter(vals)) if len(vals)==1 else None,
            source_pages=sorted({page['index']}|{f['page'] for f in question+solutions}|{a['page'] for a in answer_regions}),
            validation_evidence=dict(numberBox=q['numberBox'],explanationMarkerScore=q['explanationMarkerScore'],
                choiceGlyphsObserved=[c['value'] for c in choice_regions],continuationCandidates=len(cross)),
            validation_status='REVIEW',issues=sorted(why)))
    return results,warnings


def run(source,markers,results,continuations,out,first,last,question_top_padding=0,answer_bottom_padding=.006):
    source=source.resolve();out=out.resolve()
    if source==out or source in out.parents:raise ValueError('output inside source folder forbidden')
    if out.exists():raise ValueError('output already exists')
    base=json.loads(results.read_text(encoding='utf8')); continuation=json.loads(continuations.read_text(encoding='utf8'))
    pages={p['index']:p for p in base['pages']}; links=collections.defaultdict(list)
    for link in continuation['links']:
        if link['toPage'] not in pages:continue
        link['toFile']=pages[link['toPage']]['file']
        links[(link['fromPage'],link['fromColumn'],link['fromNumber'])].append(link)
    out.mkdir(parents=True);(out/'debug').mkdir();(out/'review-crops').mkdir()
    started=time.perf_counter();cpu_started=time.process_time();records=[]; errors=collections.Counter()
    try:
        import psutil
        process=psutil.Process(os.getpid());peak_rss=process.memory_info().rss
    except ImportError:
        process=None;peak_rss=None
    for idx in sorted(pages):
        if not first<=idx<=last:continue
        page=pages[idx];image=read_image(resolve_source(source, page['file']));items,_=assemble(page,image,markers,links,question_top_padding,answer_bottom_padding)
        records.extend(items)
        display=Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB));draw=ImageDraw.Draw(display);w,h=display.size
        for item in items:
            for area in item['question_regions']+item['solution_regions']:
                if area['page']!=idx:continue
                x,y,r,b=area['box']; draw.rectangle((x*w,y*h,r*w,b*h),outline='orange' if area['kind'].startswith('question') else 'lime',width=2)
            errors.update(item['issues'])
        display.save(out/'debug'/f'{idx:05}.png');display.close()
        # Review-only crops use unresampled original JPG pixels and explicit source boxes.
        for item in items:
            for kind in ('question_regions','solution_regions'):
                for n,area in enumerate(item[kind]):
                    original_path=(resolve_source(source, area['source'])).resolve()
                    if source not in original_path.parents:raise ValueError('source path escapes input folder')
                    with Image.open(original_path) as original:
                        ow,oh=original.size; box=area['box']; pixels=[round(box[i]*(ow if i%2==0 else oh)) for i in range(4)]
                        crop=original.crop(tuple(pixels));name=f"p{idx:05}-c{item['col']}-q{item['number']:02}-{kind}-{n}-p{area['page']:05}.png"
                        crop.save(out/'review-crops'/name);crop.close()
                        area.update(originalPixelBox=pixels,reviewCrop='review-crops/'+name)
        print(idx,page['file'],len(items),flush=True)
        if process:peak_rss=max(peak_rss,process.memory_info().rss)
    report=dict(questions=records,errorFlags=dict(errors),elapsedSeconds=round(time.perf_counter()-started,3),
                cpuSeconds=round(time.process_time()-cpu_started,3),sampledPeakRssBytes=peak_rss,gpuUsed=False,
                approved=0,status='REVIEW',questionTopPadding=question_top_padding,answerBottomPadding=answer_bottom_padding,limitations=['all crops are unsafe review candidates',
                'no validated automatic ownership or visual completeness','no automatic bank export'])
    (out/'ownership.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('source','markers','results','continuations','output'):p.add_argument(name,type=Path)
    p.add_argument('--first',type=int,default=352);p.add_argument('--last',type=int,default=366)
    p.add_argument('--question-top-padding',type=float,default=0)
    p.add_argument('--answer-bottom-padding',type=float,default=.006)
    a=p.parse_args()
    if not 0<=a.question_top_padding<=.02:p.error('question top padding must be in [0,0.02]')
    if not 0<=a.answer_bottom_padding<=.02:p.error('answer bottom padding must be in [0,0.02]')
    run(a.source,a.markers,a.results,a.continuations,a.output,a.first,a.last,a.question_top_padding,a.answer_bottom_padding)


if __name__=='__main__':main()
