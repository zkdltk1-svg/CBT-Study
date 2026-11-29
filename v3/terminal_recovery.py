"""Bounded terminal-answer retry before the immediate next printed question."""
import copy
from v3.continuations import leading_answer_candidates
from v3.ownership import fragment
from v3.recover_questions import trim_detached_footer
from v3.trim_solutions import trim_detached_top_speck


def recover_terminal(audit, q, native):
    if len(native.templates)!=4:return False
    if not q['question_regions'] or not q['solution_regions']:return False
    tail=q['solution_regions'][-1];slot=audit.slot(tail)
    if slot is None:return False
    from v3.quality_audit import label_score
    from v3.visual import read_gray
    label=read_gray(audit.markers/'answer-label.png')

    def supported(a, bounds):
        l,t,r,b=bounds
        if not (l<=a['box'][0]<a['box'][2]<=r and t<=a['box'][1]<a['box'][3]<=b
                and (a['box'][0]-l)/(r-l)>.55):return None
        if label_score(audit.image(a['page']),a['box'],label)<.80:return None
        evidence=native.classify(a)
        interior=evidence.get('registeredInterior') if evidence else None
        if (interior and interior['score']>=.80 and interior['margin']>=.12
                and interior['value']==evidence['value']):return evidence
        return None

    # Existing supported anchors retain their geometry and flow.
    for a in q['answer_region']:
        for area in q['solution_regions']:
            if a['page']==area['page'] and supported(a,area['box']):return False
    page,col=divmod(slot,2);next_page,next_col=divmod(slot+1,2)
    if next_page not in audit.pages or audit.info(next_page)['columns']!=2:return False
    if any(n['col']==col and n['box'][1]>=tail['box'][1] for n in audit.pages[page]['numbers']):return False
    following=audit.pages[next_page];gutter=audit.info(next_page)['gutter']
    l,r=(0,gutter) if next_col==0 else (gutter,1)
    starts=[n['box'][1] for n in following['numbers'] if n['col']==next_col]
    if not starts:return False  # Do not search through an unbounded blank column.
    limit=min(starts);bounds=[l,.08,r,limit];candidates=[];observed=[]
    if limit<=.08:return False
    for hit in leading_answer_candidates(audit.image(next_page),audit.markers,l,r,.08,limit):
        a=dict(hit,page=next_page,source=following['file'],ownership='unverified',method='bounded-terminal-retry')
        evidence=supported(a,bounds)
        observed.append(dict(candidate=copy.deepcopy(a),evidence=evidence,
                             supported=bool(evidence)))
        if evidence:candidates.append((a,evidence))
    attempt=dict(stage='bounded-terminal-retry',page=next_page,source=following['file'],box=bounds,
        candidates=observed,status='REVIEW')
    q['terminalRecoveryAttempt']=attempt
    if len(candidates)!=1:
        attempt['reason']='no-unique-supported-terminal-before-next-number';return False
    answer,evidence=candidates[0]
    end=answer['box'][3]+.002
    tl,tt,tr,tb=tail['box']
    if any(h[1]<.94 and h[3]>tb and h[0]<tr and h[2]>tl
           for h in audit.labels(page,'subject-heading')):
        attempt['reason']='subject-heading-in-current-tail';return False
    if (audit.strong_opening(next_page,l,r,.08,answer['box'][1])
            or any(h[1]<end and h[3]>.08 and h[0]<r and h[2]>l for h in audit.labels(next_page,'subject-heading'))):
        attempt['reason']='intervening-explanation-or-subject-heading';return False
    for other in audit.questions:
        if other is q:continue
        for field in ('question_regions','solution_regions'):
            if any(a['page']==page and a['box'][0]<tr-.01 and a['box'][2]>tl+.01
                   and a['box'][1]<.94 and a['box'][3]>tb for a in other[field]):
                attempt['reason']='current-tail-owned-by-another-question';return False
            if any(a['page']==next_page and a['box'][0]<r-.01 and a['box'][2]>l+.01
                   and a['box'][1]<answer['box'][1] and a['box'][3]>.08 for a in other[field]):
                attempt['reason']='leading-content-owned-by-another-question';return False
    # A previous weak mark cannot end an explanation in the middle of its
    # final column once the true terminal answer is supported in the next slot.
    before=copy.deepcopy(q['answer_region']);old_tail=tail['box'][:]
    extended=trim_detached_footer(audit.image(page),[*tail['box'][:3],max(tb,.94)])
    extended[3]=max(tb,extended[3])
    tail['box']=extended
    area=fragment(next_page,following['file'],
        trim_detached_top_speck(audit.image(next_page),[l,.08,r,min(limit,end)]),
        'explanation-continuation','bounded-next-slot; unique-ring-supported-terminal; no-intervening-owner')
    q['solution_regions'].append(area);answer['value']=evidence['registeredInterior']['value']
    q['answer_region']=[answer];q['answer']=answer['value']
    q['source_pages']=sorted(set(q['source_pages'])|{next_page})
    attempt['reason']='recovered-source-terminal-and-continuation'
    q.setdefault('recoveryHistory',[]).append(dict(stage='bounded-terminal-retry',beforeAnswers=before,
        beforeTail=old_tail,afterTail=tail['box'],addedRegion=copy.deepcopy(area),answerEvidence=evidence,status='REVIEW'))
    return True
