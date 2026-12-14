"""Evidence scores are provisional indicators, never measured accuracy."""
import collections
from bank import checks, manual_review_matches

CRITICAL={'answer-conflict','answer-unconfirmed','boundary-unverified','choice-missing',
          'metadata-unconfirmed','continuation-unconfirmed','solution-missing','duplicate-identity',
          'geometry-invalid','subquestions-unconfirmed','points-unconfirmed'}


def validate(q):
    p=q.get('provenance',{});issues=[]
    evidence=p.get('answerEvidence',[])
    values={e['value'] for e in evidence}
    if len(values)>1:issues.append('answer-conflict')
    if q['type']=='choice' and (not evidence or q['answer']['kind']=='unknown'):issues.append('answer-unconfirmed')
    if not p.get('boundaryVerified'):issues.append('boundary-unverified')
    if not q['solutions']:issues.append('solution-missing')
    if q['type']=='choice' and p.get('choicesObserved')!=q['options']:issues.append('choice-missing')
    if not all(q.get(k) for k in ('year','round','subject','certificate')):issues.append('metadata-unconfirmed')
    if p.get('continuationPossible'):issues.append('continuation-unconfirmed')
    if q['type']!='choice':
        if not q.get('subquestions'):issues.append('subquestions-unconfirmed')
        if q.get('points') is None:issues.append('points-unconfirmed')
    legacy=checks(q)
    if any('잘린' in r or '노출' in r for r in legacy):issues.append('geometry-invalid')
    scores=dict(region=.98 if p.get('boundaryVerified') else .4,
                choices=1 if q['type']!='choice' or p.get('choicesObserved')==q['options'] else 0,
                answer=.8 if len(values)==1 else 0,
                explanation=.8 if q['solutions'] else 0,
                metadata=.8 if not any(k=='metadata-unconfirmed' for k in issues) else 0,
                imageIntegrity=0 if 'geometry-invalid' in issues else .5)
    # A single OCR agreement is not independent source verification.
    if q['type']=='choice' and not p.get('answerVerified'):issues.append('answer-unconfirmed')
    issues=sorted(set(issues+q.get('sequenceIssues',[])))
    grade='D' if any(k in issues for k in ('answer-conflict','geometry-invalid','duplicate-identity')) else 'C' if any(k in CRITICAL for k in issues) else 'B' if issues or legacy else 'A'
    q['validation']=dict(grade=grade,issues=issues,scores=scores,provisional=True,
                          reasons=legacy,ruleVersion=p.get('profileVersion'),accuracyMeasured=False)
    # A quality pass can retain a prior review. It cannot approve a new candidate.
    eligible=grade=='A' and not legacy
    reviewed=q.get('status')=='ready'
    q['status']='ready' if eligible and reviewed else 'review'
    q['reasons']=issues+legacy
    if eligible and not reviewed:
        q['reasons'].append('원문과 정답의 명시적 검수 필요')
    return q['validation']


def validate_book(questions, *, project=None):
    groups=collections.defaultdict(list)
    for q in questions:groups[tuple(q.get(k) for k in ('certificate','year','round','subject'))].append(q)
    findings=[]
    for key,qs in groups.items():
        nums=collections.Counter(q['number'] for q in qs)
        for q in qs:
            q['sequenceIssues']=[]
            if nums[q['number']]>1 and all(key):q['sequenceIssues'].append('duplicate-identity')
            if project is not None and q.get('status') == 'ready' and 'manualReview' in q:
                # Keep an unchanged human decision across a new OCR run. The
                # provisional score cannot supply or replace this decision.
                if (not q['sequenceIssues'] and not checks(q)
                        and manual_review_matches(project, q)):
                    q['validation'] = dict(manualReviewRetained=True, accuracyMeasured=False,
                                           issues=[], provisional=False)
                    continue
                q['status'] = 'review'
            validate(q)
        values = sorted(nums)
        gaps = [(a + 1, b - 1) for a, b in zip(values, values[1:]) if b > a + 1]
        if gaps:
            # A misread page number can be huge. Report its range without
            # allocating a list proportional to the printed number.
            if sum(last - first + 1 for first, last in gaps) > 10000:
                findings.append(dict(type='number-gaps', metadata=key, ranges=gaps))
            else:
                missing = [i for first, last in gaps for i in range(first, last + 1)]
                findings.append(dict(type='number-gaps', metadata=key, numbers=missing))
    # Never infer whole-book expected count from extraction count.
    return dict(findings=findings,expectedQuestionCount=None,coverageVerified=False,
                extracted=len(questions),approved=sum(q['status']=='ready' for q in questions),
                held=sum(q['status']!='ready' for q in questions))
