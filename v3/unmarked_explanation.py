"""Bounded fallback for four single-line choices followed by a labelled table.

This narrow layout yields source candidates, never an approved question. A
multiline choice, missing choice, competing answer or weak table leaves it open.
"""
from v3.source_files import resolve_source
import json
import cv2
import numpy as np
from PIL import Image
from v3.visual import template_hits
from v3.ownership import fragment
from v3.continuations import leading_answer_candidates


def runs(active):
    edges=np.diff(np.r_[False,active,False].astype(int))
    spans=list(zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)))
    merged=[]
    for a,b in spans:
        if merged and a-merged[-1][1]<=3:merged[-1]=(merged[-1][0],b)
        else:merged.append((a,b))
    return merged


def propose(source,markers,page,q,analysis,info):
    if q['solution_regions'] or q['answer_region'] or info['columns']!=2:return None
    manifest=markers/'manifest.json'
    if not manifest.exists():return None
    col=q['col'];left,right=(0,info['gutter']) if col==0 else (info['gutter'],1)
    later=[n for n in page['numbers'] if n['col']==col and n['box'][1]>q['validation_evidence']['numberBox'][1]]
    limit=min(n['box'][1] for n in later) if later else .94
    top=q['validation_evidence']['numberBox'][1]
    answers=leading_answer_candidates(analysis,markers,left,right,top,limit)
    answers=[a for a in answers if (a['box'][0]-left)/(right-left)>.55 and (a.get('score') or 0)>.6]
    if len(answers)!=1:return None
    answer=answers[0]
    path=(resolve_source(source, page['file'])).resolve()
    if source.resolve() not in path.parents:raise ValueError('source escapes input')
    with Image.open(path) as original:gray=np.array(original.convert('L'))
    h,w=gray.shape;l,r=round(left*w),round(right*w);t,b=round(top*h),round(answer['box'][1]*h)
    if b-t<100:return None
    roi=gray[t:b,l:r];spec=json.loads(manifest.read_text(encoding='utf8'))['templates'];hits=[]
    for value in range(1,5):
        entry=next((a for a in spec if a['file']==f'choice-{value}.png'),None)
        if not entry:return None
        path=(resolve_source(source, entry['sourceFile'])).resolve()
        if source.resolve() not in path.parents:raise ValueError('training escapes input')
        with Image.open(path) as im:template=np.array(im.convert('L').crop(entry['sourceBox']))
        for hit in template_hits(roi,template,.80,scales=(.95,1,1.05)):
            x,y,rr,bb=hit['box']
            if x<(r-l)*.45:hits.append(dict(value=value,score=hit['score'],box=[x+l,y+t,rr+l,bb+t]))
    groups=[]
    for hit in sorted(hits,key=lambda a:a['score'],reverse=True):
        group=next((g for g in groups if abs(hit['box'][0]-g[0]['box'][0])<12 and abs(hit['box'][1]-g[0]['box'][1])<12),None)
        if group is None:groups.append([hit])
        else:group.append(hit)
    chosen=[]
    for group in groups:
        best=group[0]
        if best['score']<.85 or any(a['value']!=best['value'] and best['score']-a['score']<.04 for a in group[1:]):continue
        chosen.append(best)
    chosen.sort(key=lambda a:a['box'][1]);chosen=chosen[:4]
    if [a['value'] for a in chosen]!=[1,2,3,4]:return None
    boxes=[a['box'] for a in chosen];diameter=float(np.median([a[3]-a[1] for a in boxes]));pitch=np.diff([a[1] for a in boxes])
    if max(a[0] for a in boxes)-min(a[0] for a in boxes)>diameter*.25:return None
    if min(pitch)<diameter*1.25 or max(pitch)>min(pitch)*1.25:return None
    body_left=min(a[0] for a in boxes)
    ink=gray[boxes[0][1]:b,body_left:r]<175
    lines=runs(ink.sum(axis=1)>=3);offset=boxes[0][1]
    lines=[(a+offset,z+offset) for a,z in lines]
    option_lines=[]
    for x,y,rr,bb in boxes:
        matches=[row for row in lines if row[0]<=y+diameter*.3 and row[1]>=bb-diameter*.3]
        if len(matches)!=1 or matches[0][1]-matches[0][0]>diameter*1.4:return None
        option_lines.append(matches[0])
    # No extra continuation line is permitted between options.
    if any(a>option_lines[0][0] and z<option_lines[-1][1] and (a,z) not in option_lines for a,z in lines):return None
    following=[row for row in lines if row[0]>option_lines[-1][1]]
    if not following:return None
    heading=following[0];gap=heading[0]-option_lines[-1][1]
    if not diameter*.5<=gap<=diameter*2 or heading[1]-heading[0]>diameter*1.5:return None
    tablemask=(gray[heading[0]:b,body_left:r]<175).astype('uint8')
    horizontal=cv2.morphologyEx(tablemask,cv2.MORPH_OPEN,np.ones((1,max(3,round(tablemask.shape[1]*.55))),np.uint8))
    rules=runs(horizontal.sum(axis=1)>tablemask.shape[1]*.5)
    vertical=cv2.morphologyEx(tablemask,cv2.MORPH_OPEN,np.ones((max(3,round(diameter*3)),1),np.uint8))
    if len(rules)<3 or rules[0][0]>diameter*1.7 or not vertical.any():return None
    split=round((option_lines[-1][1]+heading[0])/2)
    qtop=max(0,round((top-.012)*h));end=round((answer['box'][3]+.002)*h)
    qboxes=[[l,qtop,r,split]];sboxes=[[l,split,r,end]];excluded=[]
    # A dense editorial side panel outside the aligned choice/table body can
    # be isolated without discarding the printed reference box above it.
    side=(gray[boxes[0][1]:b,l:body_left]<80).astype('uint8')
    opened=cv2.morphologyEx(side,cv2.MORPH_OPEN,np.ones((9,9),np.uint8))
    _,_,stats,_=cv2.connectedComponentsWithStats(opened,8)
    panels=[(x+l,y+boxes[0][1],ww,hh) for x,y,ww,hh,a in stats[1:]
            if ww>diameter*2 and hh>diameter*2 and a/(ww*hh)>.4]
    if len(panels)>1:return None
    if panels:
        x,y,ww,hh=panels[0];cut=x+ww+3;bottom=y+hh+2
        if not y<split<bottom or cut>=body_left:return None
        # Move the width transition into a verified inter-option gap. A panel
        # starting beside a glyph must not split that glyph across two images.
        crossed=next((row for row in option_lines if row[0]<y<row[1]),None)
        if crossed:
            previous=[row[1] for row in option_lines if row[1]<crossed[0]]
            if not previous:return None
            y=round((max(previous)+crossed[0])/2)
        qboxes=[[l,qtop,r,y],[cut,y,r,split]]
        sboxes=[[cut,split,r,bottom],[l,bottom,r,end]]
        excluded=[dict(box=[l/w,y/h,cut/w,bottom/h],reason='dense-editorial-panel-outside-choice-and-table-body')]
    normalize=lambda box:[float(v)/(w if i%2==0 else h) for i,v in enumerate(box)]
    make=lambda box,kind:fragment(page['index'],page['file'],normalize(box),kind,'native-four-single-line-choices; separated-heading; table-rules; unique-terminal-answer')
    return dict(question=[make(z,'question-and-choices') for z in qboxes],solution=[make(z,'explanation') for z in sboxes],
        answer=dict(answer,page=page['index'],source=page['file'],ownership='unverified',method='unmarked-table-explanation-candidate'),
        evidence=dict(choices=chosen,headingRow=[int(v) for v in heading],tableRules=len(rules),excludedEditorial=excluded,
                      searchBox=[left,top,right,limit],status='REVIEW'))
