"""Associate visual continuation *candidates* in reading order, never approve."""
from v3.source_files import resolve_source
import argparse
import json
from collections import Counter
from pathlib import Path

import cv2
from PIL import Image
from v3.survey import layout
from v3.visual import read_image, read_gray, template_hits


def leading_answer_candidates(image, markers, x0, x1, y0, y1):
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY); h,w=gray.shape
    if y1-y0<.02: return []
    hits=template_hits(gray,read_gray(markers/'answer-label.png'),.75)
    answer=[]
    for hit in hits:
        x,y,r,b=hit['box']
        if not (x0<=x/w<x1 and y0<=y/h<y1): continue
        roi=gray[max(0,y-4):min(h,b+4),r:min(w,r+30)]
        scores=[]
        for value in range(1,5):
            patch=read_gray(markers/f'answer-{value}.png')
            if roi.shape[0]>=patch.shape[0] and roi.shape[1]>=patch.shape[1]:
                _,score,_,_=cv2.minMaxLoc(cv2.matchTemplate(roi,patch,cv2.TM_CCOEFF_NORMED))
                scores.append((float(score),value))
        scores.sort(reverse=True)
        answer.append(dict(box=[x/w,y/h,r/w,b/h], value=scores[0][1] if scores else None,
                           score=round(scores[0][0],4) if scores else None,
                           margin=round(scores[0][0]-scores[1][0],4) if len(scores)>1 else None))
    return answer


def associate_slots(slots):
    """Attach candidate leading areas to the latest unresolved question.

    Evidence is deliberately weak: these are review candidates, not ownership
    proofs. In particular, empty regions and intervening headers are not proof.
    """
    pending=None; links=[]; errors=Counter()
    for slot in slots:
        if slot['col'] is None:
            if pending: errors['continuation-blocked-by-layout']+=1
            pending=None
            continue
        lead=slot['leading']; candidates=lead.get('answers',[])
        if pending and candidates:
            if len(candidates)==1 and candidates[0]['value'] is not None:
                links.append(dict(fromPage=pending['page'],fromNumber=pending['number'],
                    fromColumn=pending['col'],toPage=slot['page'],toColumn=slot['col'],
                    area=lead['area'],answerCandidate=candidates[0],status='review',
                    reasons=['continuation-ownership-unverified','region-unverified']))
                pending=None
            else: errors['ambiguous-leading-answers']+=1
        elif candidates and pending is None:
            errors['orphan-leading-answer']+=len(candidates)
        if slot['questions']:
            last=slot['questions'][-1]
            if pending: errors['continuation-unresolved-before-next-question']+=1
            pending=dict(page=slot['page'],col=slot['col'],number=last['number']) if not last['answerCandidates'] else None
    if pending: errors['continuation-unresolved-at-end']+=1
    return links, dict(errors)


def inspect(source,markers,results,out):
    if out.exists(): raise ValueError('output already exists')
    report=json.loads(results.read_text(encoding='utf8')); slots=[]; errors=Counter()
    for page in report['pages']:
        image=read_image(resolve_source(source, page['file']))
        pil=Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB)); info=layout(pil);pil.close()
        if info['columns']!=2:
            errors['ambiguous-column-layout']+=1
            # A no-question full-page explanation can supply a review candidate;
            # this does not infer that it belongs to the pending question.
            if not page['regions'] and not page['numbers']:
                gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY);h,w=gray.shape
                labels=[m for m in template_hits(gray,read_gray(markers/'explanation.png'),.75)
                        if .08<m['box'][1]/h<.94]
                answers=leading_answer_candidates(image,markers,0,1,.08,.94)
                if len(labels)==1 and len(answers)==1:
                    y0=labels[0]['box'][1]/h
                    slots.append(dict(page=page['index'],col='full',leading=dict(area=[0,y0,1,.94],answers=answers),questions=[]))
                    errors['full-page-explanation-candidate']+=1
                    continue
            # Never infer two-column ownership on a page that did not pass layout detection.
            slots.append(dict(page=page['index'],col=None,leading=dict(area=None,answers=[]),questions=[]))
            continue
        gutter=info['gutter']
        for col,(left,right) in enumerate(((0,gutter),(gutter,1))):
            questions=[q for q in page['regions'] if q['col']==col]
            top=questions[0]['numberBox'][1] if questions else .94
            area=[left,.08,right,max(.08,top-.004)]
            answers=leading_answer_candidates(image,markers,*[area[i] for i in (0,2,1,3)])
            for q in questions:
                if q['questionCandidate'] is None: errors['missing-explanation-marker']+=1
                if not q['answerCandidates']: errors['missing-answer-candidate']+=1
                if len({a['value'] for a in q['answerCandidates']})>1: errors['conflicting-answers']+=1
            slots.append(dict(page=page['index'],col=col,leading=dict(area=area,answers=answers),questions=questions))
        errors.update(f['type'] for f in page.get('sequenceFindings',[]))
    links,association_errors=associate_slots(slots);errors.update(association_errors)
    result=dict(sourceResults=str(results),links=links,errors=dict(errors),slots=slots,
                status='review',limitations=['ownership and image boundaries remain unverified',
                'only leading printed answers considered','not an auto-approved bank'])
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path);p.add_argument('markers',type=Path)
    p.add_argument('results',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args();r=inspect(a.source,a.markers,a.results,a.output)
    print(json.dumps(dict(links=len(r['links']),errors=r['errors']),ensure_ascii=False))


if __name__=='__main__': main()
