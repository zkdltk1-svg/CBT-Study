"""Evidence-based answer ownership and crop boundaries; no automatic approval."""
from v3.source_files import resolve_source
import copy
import json

import cv2
import numpy as np
from PIL import Image

from v3.continuation_gaps import GapAudit, overlaps
from v3.refine_glyph import classify
from v3.answer_strokes import classify_stroke, NativeStrokes
from v3.trim_solutions import trim_exam_opening_header
from v3.visual import read_gray


def footer_marks(image):
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY);h,w=gray.shape
    _,_,stats,_=cv2.connectedComponentsWithStats((gray<175).astype('uint8'),8)
    result=[]
    for x,y,cw,ch,ink in stats[1:]:
        if (y>.89*h and .012*h<=cw<=.045*h and .012*h<=ch<=.045*h
                and .75<=cw/ch<=1.3 and ink/(cw*ch)>=.55):
            neighbours=sum(1 for xx,yy,ww,hh,aa in stats[1:]
                if x+cw<xx<x+.35*w and y<=yy<y+.04*h and .003*h<hh<.023*h and aa>=8)
            if neighbours>=3:
                result.append(dict(box=[x/w,y/h,(x+cw)/w,(y+ch)/h],
                    patch=cv2.resize(gray[y:y+ch,x:x+cw],(40,40))))
    return result


def repeated_footer(audit, page, box, marks):
    image=audit.image(page);h,w=image.shape[:2]
    for mark in marks.setdefault(page,footer_marks(image)):
        x,y,r,b=mark['box']
        if not box[0]<=x<box[2] or not box[1]<y<box[3]:continue
        for peer in range(page-2,page+3):
            if peer==page or peer not in audit.pages:continue
            for other in marks.setdefault(peer,footer_marks(audit.image(peer))):
                if abs(x-other['box'][0])>.03 or abs(y-other['box'][1])>.015:continue
                score=float(np.corrcoef(mark['patch'].ravel(),other['patch'].ravel())[0,1])
                if score<.85:continue
                # Repeated badge AND adjacent footer typography are required.
                # Whitespace alone is insufficient. Never cut connected body ink.
                l=round((box[0]+.025*(box[2]-box[0]))*w)
                rr=round((box[2]-.025*(box[2]-box[0]))*w)
                top=max(round(box[1]*h),round((y-.012)*h));end=round(y*h)
                gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
                empty=np.flatnonzero((gray[top:end,l:rr]<235).sum(axis=1)<4)
                if len(empty):
                    cut=(top+int(empty[-1])+1)/h
                    return [box[0],box[1],box[2],cut],dict(peerPage=peer,score=round(score,4),badge=mark['box'])
    return None


def label_score(image, box, template):
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY);h,w=gray.shape
    x,y,r,b=[round(v*(w if i%2==0 else h)) for i,v in enumerate(box)]
    roi=gray[max(0,y-3):min(h,b+4),max(0,x-3):min(w,r+4)]
    scores=[]
    for scale in (.92,1.,1.08):
        patch=cv2.resize(template,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
        if patch.shape[0]<=roi.shape[0] and patch.shape[1]<=roi.shape[1]:
            scores.append(float(cv2.minMaxLoc(cv2.matchTemplate(roi,patch,cv2.TM_CCOEFF_NORMED))[1]))
    return max(scores,default=0)


def run(source, markers, visual, ownership, output):
    source,output=source.resolve(),output.resolve()
    if output.exists() or output==source or source in output.parents:
        raise ValueError('output exists or is inside source')
    pages={p['index']:p for p in json.loads(visual.read_text(encoding='utf8'))['pages']}
    data=json.loads(ownership.read_text(encoding='utf8'))
    audit=GapAudit(source,markers,pages,data['questions'])
    templates=[read_gray(markers/f'answer-{i}.png') for i in range(1,5)]
    label=read_gray(markers/'answer-label.png')
    native=NativeStrokes(source,markers)
    numbered=[]
    for q in data['questions']:
        number=q.get('validation_evidence',{}).get('numberBox')
        if number:numbered.append((q['page'],q['col'],number[1],q))
    numbered.sort(key=lambda row:row[:3])
    opening = numbered[0] if numbered and numbered[0][1] == 0 else None
    marks={};changes=[]
    for q in data['questions']:
        # A second audit follows late overlap separation. Retain the first
        # pass's conflicting candidates and warnings, even when resolved now.
        if q.get('answerAudit') is not None:
            q.setdefault('qualityPassHistory', []).append(dict(
                answerAudit=copy.deepcopy(q['answerAudit']),
                warnings=copy.deepcopy(q.get('qualityWarnings', [])),
                changes=copy.deepcopy(q.get('qualityHistory', [])), status='REVIEW'))
        warnings=[];history=[]
        def warn(code, area=None, **extra):
            event=dict(code=code,stage='quality-audit',page=q['page'],number=q['number'],**extra)
            if area:event.update(page=area['page'],source=area['source'],box=area['box'])
            if event not in warnings:warnings.append(event)
        for key in ('question_regions','solution_regions'):
            if not q[key]:warn('question-image-not-generated' if key=='question_regions' else
                               'solution-image-not-generated',reason='no-source-region; absence-not-established')
        original=copy.deepcopy(q['answer_region'])
        candidates=copy.deepcopy(original)
        for a in q.get('answer_refinement',{}).get('rejected',[]):
            if a not in candidates:candidates.append(copy.deepcopy(a))
        accepted=[]
        for a in candidates:
            im=audit.image(a['page']);interior=classify(im,a,templates)
            strokes=classify_stroke(im,a,templates)
            score=label_score(im,a['box'],label)
            covered=[r for r in q['solution_regions'] if r['page']==a['page'] and overlaps(r['box'],a['box'])]
            trailing=any((a['box'][0]-r['box'][0])/(r['box'][2]-r['box'][0])>.55 for r in covered)
            # A separately cropped answer band already supplies a trailing-edge
            # proof from the overlap splitter; its narrow width is not a column.
            trailing=trailing or any(r.get('kind')=='answer' for r in covered)
            ownkey=(q['page'],q['col'],q.get('validation_evidence',{}).get('numberBox',[0,0])[1])
            slot=audit.answer_slot(q,a)
            key=(*divmod(slot,2),a['box'][1]) if slot is not None else None
            nextq=next((item for item in numbered if item[:3]>ownkey),None)
            owner_ok=bool(covered and key and key>ownkey and (not nextq or key<nextq[:3])
                          and q['question_regions'] and not q.get('continuationWarnings'))
            slot_paths=[audit.path_slots(r) for r in q['solution_regions']]
            slots=[s for path in slot_paths for s in path]
            if any(not path for path in slot_paths) or any(b-a>1 for a,b in zip(slots,slots[1:])):
                owner_ok=False
            tail_slot=audit.slot(q['question_regions'][-1]) if q['question_regions'] else None
            if slots and (tail_slot is None or slots[0] is None or slots[0]-tail_slot>1):
                owner_ok=False
            whole=a.get('score') or 0; margin=a.get('margin') or 0
            strong=bool(interior and interior['score']>=.80 and interior['margin']>=.12)
            stroke_strong=bool(strokes and strokes['score']>=.80 and strokes['margin']>=.12
                               and interior and strokes['value']==interior['value'])
            native_result=None
            registered_strong=False
            if not strong and not stroke_strong and owner_ok and score>=.75 and trailing:
                native_result=native.classify(a)
                stroke_strong=bool(native_result and native_result['score']>=.80 and native_result['margin']>=.12
                                   and interior and native_result['value']==interior['value'])
                registered=native_result.get('registeredInterior') if native_result else None
                registered_strong=bool(registered and registered['score']>=.80 and registered['margin']>=.12
                                       and registered['value']==native_result['value'])
            disagreement=bool(interior and interior['value']!=a['value']
                              and interior['score']>=.55 and interior['margin']>=.10)
            weak=whole<.50 and (not interior or interior['score']<.50)
            evidence=dict(candidate=copy.deepcopy(a),labelScore=round(score,4),interior=interior,strokes=strokes,nativeStrokes=native_result,
                          insideSolution=bool(covered),trailingPosition=trailing,ownerPathValid=owner_ok)
            previous_rejection=q.get('answer_refinement',{})
            anchor=previous_rejection.get('accepted')
            rejected_body_mark=bool(weak and not strokes and not native_result and anchor
                and a in previous_rejection.get('rejected',[]) and anchor['page']==a['page']
                and a['box'][3]<anchor['box'][1] and previous_rejection.get('basis')=='unique-strong-candidate')
            if weak and (not trailing or rejected_body_mark):
                evidence['decision']='rejected-mark-without-answer-glyph'
            elif not owner_ok:
                evidence['decision']='unresolved-ownership';warn('answer-ownership-unresolved',a,evidence=evidence)
            elif score<.75 or not trailing:
                evidence['decision']='unresolved-label-position';warn('answer-label-or-position-ambiguous',a,evidence=evidence)
            elif registered_strong or stroke_strong or (strong and (not disagreement or not (whole>=.8 and margin>=.1))):
                evidence['decision']='visual-candidate-supported'
                a['value']=registered['value'] if registered_strong else interior['value'];accepted.append(a)
            elif not disagreement and whole>=.75 and margin>=.10 and not a.get('previousValue'):
                evidence['decision']='existing-candidate-supported';accepted.append(a)
            else:
                evidence['decision']='unresolved-glyph';warn('answer-glyph-disagreement' if disagreement else
                    'answer-glyph-low-confidence',a,evidence=evidence)
            history.append(evidence)
        # Keep every candidate, including rejected marks and previous values.
        q['answerAudit']=dict(inputAnswer=q['answer'],candidates=history,acceptedValue=None,status='REVIEW')
        if len(accepted)==1 and all(e['decision'] in ('visual-candidate-supported','existing-candidate-supported',
                                      'rejected-mark-without-answer-glyph') for e in history):
            winner=accepted[0]
            if original!=[winner] or q['answer']!=winner['value']:
                changes.append(dict(page=q['page'],number=q['number'],type='answer-candidate-recovered',
                                    before=q['answer'],after=winner['value']))
            q['answer_region']=[winner];q['answer']=winner['value']
            q['answerAudit']['acceptedValue']=winner['value']
            # A printed terminal answer may end the solution before a following
            # question/title. Do not discard content on an unanchored blank gap.
            for area in q['solution_regions']:
                if area['page']!=winner['page'] or not overlaps(area['box'],winner['box']):continue
                end=winner['box'][3]+.002
                winner_slot=audit.answer_slot(q,winner)
                next_starts=[row for row in numbered if row[:3]>(*divmod(winner_slot,2),winner['box'][1])]
                if next_starts and next_starts[0][0:2]==divmod(winner_slot,2) and area['box'][3]>end:
                    before=area['box'][:];area['box'][3]=end
                    changes.append(dict(page=q['page'],number=q['number'],type='terminal-answer-boundary',
                                        before=before,after=area['box'][:],source=area['source']))
        else:
            if not candidates:warn('answer-candidate-missing',attempt=q.get('terminalRecoveryAttempt'))
            if len(accepted)>1:warn('answer-candidates-conflict',candidates=accepted)
        for area in q['solution_regions']:
            # A continuation may be added after the trim stage. Apply the
            # opening-page rule to a right-column fragment reached from the left.
            if (opening and q['page'] == area['page'] == opening[0] and q['col'] == 0
                    and audit.slot(area) == area['page']*2+1
                    and any(r['page'] == area['page'] and audit.slot(r) == area['page']*2
                            for r in q['solution_regions']) and area['box'][1] <= .10):
                trimmed = trim_exam_opening_header(audit.image(area['page']), area['box'], opening[2], pale_banner=True)
                if (trimmed != area['box'] and not any(a['page'] == area['page']
                        and overlaps(a['box'], area['box']) and a['box'][1] < trimmed[1]
                        for a in q['answer_region'])):
                    before = area['box'][:]
                    area['box'] = trimmed
                    changes.append(dict(page=q['page'], number=q['number'], type='exam-opening-header-removed',
                                        before=before, after=trimmed[:], source=area['source']))
            if not any(a['page']==area['page'] and overlaps(a['box'],area['box']) for a in q['answer_region']):
                footer=repeated_footer(audit,area['page'],area['box'],marks)
                if footer:
                    before=area['box'][:];area['box']=footer[0]
                    changes.append(dict(page=q['page'],number=q['number'],type='repeated-footer-removed',
                                        before=before,after=area['box'][:],source=area['source'],evidence=footer[1]))
            for heading in audit.labels(area['page'],'subject-heading'):
                if overlaps(heading,area['box']):
                    im=audit.image(area['page']);h,w=im.shape[:2]
                    x,y,r,b=[round(v*(w if i%2==0 else h)) for i,v in enumerate(heading)]
                    badge=cv2.cvtColor(im[y:b,x:x+max(1,round((r-x)*.27))],cv2.COLOR_BGR2GRAY)
                    dark=float((badge<100).mean()) if badge.size else 0
                    if dark<.15:
                        q.setdefault('qualityNotes',[]).append(dict(code='heading-match-without-printed-subject-badge',
                            page=area['page'],source=area['source'],box=heading,darkFraction=dark,
                            decision='not-a-subject-heading; source-preserved'))
                    else:warn('subject-heading-in-solution',area,headingBox=heading)
            for row in numbered:
                if row[3] is q or row[0]!=area['page']:continue
                number=row[3]['validation_evidence']['numberBox']
                if overlaps(number,area['box']):warn('other-question-in-solution',area,otherNumber=row[3]['number'])
        for area in q['question_regions']:
            for other in data['questions']:
                for answer in other['answer_region']:
                    if answer['page']==area['page'] and overlaps(answer['box'],area['box']):
                        warn('printed-answer-in-question-image',area,answerOwner=dict(page=other['page'],number=other['number']),answerBox=answer['box'])
        q['qualityWarnings']=warnings
        q['source_pages']=sorted({q['page']}|{a['page'] for k in
            ('question_regions','solution_regions','answer_region') for a in q[k]})
        q['qualityHistory']=[c for c in changes if (c['page'],c['number'])==(q['page'],q['number'])]
        q['validation_status']='REVIEW'
    # Refresh only modified geometry crops; final export always uses source pixels.
    output.mkdir(parents=True);(output/'review-crops').mkdir()
    for q in data['questions']:
        for index,area in enumerate(q['solution_regions']):
            with Image.open(resolve_source(source, area['source'])) as im:
                w,h=im.size;box=[round(v*(w if i%2==0 else h)) for i,v in enumerate(area['box'])]
                if area.get('originalPixelBox')==box:continue
                name=f"p{q['page']:05}-c{q['col']}-q{q['number']:02}-solution-{index}.png"
                im.crop(box).save(output/'review-crops'/name)
                area.update(originalPixelBox=box,reviewCrop='review-crops/'+name)
    data['qualityAudit']=dict(changes=changes,warnings=sum(len(q['qualityWarnings']) for q in data['questions']),status='REVIEW')
    (output/'ownership.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    return data['qualityAudit']
