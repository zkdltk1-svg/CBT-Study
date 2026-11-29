"""Experimental visual boundary suggestions; never approves an item."""
from v3.source_files import resolve_source
import argparse
import collections
import json
import time
from pathlib import Path
import cv2
import numpy as np
from v3.visual import read_image


def start_for_number(gray,number_box,question_box,previous_answers):
    h,w=gray.shape; x0,y0,x1,y1=number_box
    start=int(y0*h); left=max(0,int((x0-.015)*w));right=min(w,int((x1+.015)*w))
    upper=max(0,start-int(.03*h)); mask=(gray[upper:start,left:right]<160)
    # Traverse upward from the number through stars, stopping at a sustained gap.
    occupied=mask.sum(axis=1)>1;last=start;gap=0
    for j in range(len(occupied)-1,-1,-1):
        if occupied[j]: last=upper+j;gap=0
        else:
            gap+=1
            if gap>=8:break
    proposed=max(0,last-2)/h; conflicts=[]
    for a in previous_answers:
        if a['box'][1]<y0 and a['box'][3]>proposed:
            proposed=max(proposed,a['box'][3]+2/h);conflicts.append('previous-answer-limits-start')
    box=question_box[:];box[1]=min(y0,proposed)
    return box,dict(startMethod='number-adjacent-ink-and-gap',conflicts=conflicts)


def overlap_ratio(a,b):
    x=max(0,min(a[2],b[2])-max(a[0],b[0]));y=max(0,min(a[3],b[3])-max(a[1],b[1]))
    inter=x*y;union=(a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-inter
    return inter/union if union>0 else 0


def ending(q,next_q):
    answers=q['answer_region'];plausible=[];rejected=[];duplicates=[]
    for a in answers:
        # Low digit score is not a valid printed-answer classification. If it
        # overlaps the next number's star zone, keep the rejection as evidence.
        b=a['box']; near_next=bool(next_q and next_q['page']==a['page'] and
            abs(b[0]-next_q['validation_evidence']['numberBox'][0])<.04 and
            0<=next_q['validation_evidence']['numberBox'][1]-b[1]<.035)
        if (a['score'] or 0)<.6 and near_next:
            rejected.append(dict(candidate=a,reason='weak-glyph-in-next-number-star-zone'))
        else:
            match=next((p for p in plausible if p['page']==a['page'] and p['value']==a['value']
                        and overlap_ratio(p['box'],a['box'])>=.5),None)
            if match:duplicates.append(dict(candidate=a,reason='same-value-overlapping-label'))
            else:plausible.append(a)
    if len(plausible)!=1:return None,dict(accepted=plausible,rejected=rejected,duplicates=duplicates,reason='ambiguous-answer-markers')
    return plausible[0],dict(accepted=plausible,rejected=rejected,duplicates=duplicates,reason='single-candidate-not-verified')


def run(source,ownership,out):
    if out.exists():raise ValueError('output exists')
    data=json.loads(ownership.read_text(encoding='utf8'));questions=data['questions'];pages=collections.defaultdict(list)
    for q in questions:pages[q['page']].append(q)
    out.mkdir(parents=True);(out/'debug').mkdir(); results=[];started=time.perf_counter()
    for page,items in sorted(pages.items()):
        image=read_image(resolve_source(source, items[0]['source']));gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY);h,w=gray.shape
        for q in items:
            if not q['question_regions'] or not q['solution_regions']:continue
            nearby=[z for z in items if z['col']==q['col'] and z['number']!=q['number']]
            later=sorted((z for z in nearby if z['validation_evidence']['numberBox'][1]>q['validation_evidence']['numberBox'][1]),key=lambda z:z['validation_evidence']['numberBox'][1])
            before=[z for z in nearby if z['validation_evidence']['numberBox'][1]<q['validation_evidence']['numberBox'][1]]
            previous=[a for z in before for a in z['answer_region'] if a['page']==page]
            qbox,evidence=start_for_number(gray,q['validation_evidence']['numberBox'],q['question_regions'][0]['box'],previous)
            mark,mark_evidence=ending(q,later[0] if later else None)
            sbox=q['solution_regions'][0]['box'][:]
            if mark and mark['page']==page:
                # Bound the crop after actual label plus the source glyph area.
                sbox[3]=min(sbox[3],mark['box'][3]+.002)
            entry=dict(page=page,number=q['number'],source=q['source'],questionBox=qbox,solutionBox=sbox,
                answer=q['answer'],startEvidence=evidence,answerEvidence=mark_evidence,
                status='REVIEW',issues=[])
            if evidence['conflicts']:entry['issues'].extend(evidence['conflicts'])
            if mark is None:entry['issues'].append('answer-marker-unresolved')
            results.append(entry)
            x,y,r,b=qbox;cv2.rectangle(image,(int(x*w),int(y*h)),(int(r*w),int(b*h)),(0,165,255),2)
            x,y,r,b=sbox;cv2.rectangle(image,(int(x*w),int(y*h)),(int(r*w),int(b*h)),(0,255,0),2)
        cv2.imencode('.png',image)[1].tofile(str(out/'debug'/f'{page:05}.png'))
    report=dict(questions=results,elapsedSeconds=round(time.perf_counter()-started,3),
                approved=0,status='experimental-review',limitations=['no independent content-completeness proof',
                'connected stars may not be separated from nearby ink','no automatic promotion'])
    (out/'adaptive.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);p.add_argument('ownership',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args();r=run(a.source,a.ownership,a.output)
    print(json.dumps(dict(candidates=len(r['questions']),elapsedSeconds=r['elapsedSeconds'],approved=0)))


if __name__=='__main__':main()
