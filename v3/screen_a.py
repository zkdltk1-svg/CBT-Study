"""Screen simple same-column candidates and enforce observable safety checks.

This module does not auto-certify source completeness or export training banks.
"""
from collections import Counter


def contains(outer,inner):
    return outer[0]<=inner[0] and outer[1]<=inner[1] and outer[2]>=inner[2] and outer[3]>=inner[3]


def overlap(a,b):
    return max(a[0],b[0])<min(a[2],b[2]) and max(a[1],b[1])<min(a[3],b[3])


def check_observations(candidate, observed):
    """Check structural facts supplied by an independent source observer.

    These are checks, not a complete detector: missing source observations must
    not be interpreted as proof that there are no missing diagrams or glyphs.
    """
    issues=[]; question=candidate['question']; solutions=candidate['solutions']; num=candidate['number']
    own_numbers=[m for m in observed['numberMarkers'] if m['number']==num]
    if len(own_numbers)!=1 or not any(p['page']==own_numbers[0]['page'] and contains(p['box'],own_numbers[0]['box']) for p in question):
        issues.append('question-number-not-contained')
    for kind in ('choices','diagrams'):
        for obj in observed[kind]:
            if not any(p['page']==obj['page'] and contains(p['box'],obj['box']) for p in question):
                issues.append(f'{kind}-clipped')
    if {c['value'] for c in observed['choices']}!={1,2,3,4}:issues.append('choices-not-observed')
    for marker in observed['numberMarkers']:
        if marker['number']!=num and any(p['page']==marker['page'] and overlap(p['box'],marker['box']) for p in question):
            issues.append('next-question-included')
    for ans in observed['answerMarks']:
        if any(p['page']==ans['page'] and overlap(p['box'],ans['box']) for p in question):issues.append('answer-exposed')
    own=[a for a in observed['answerMarks'] if a['id']==candidate['answerId']]
    if len(own)!=1 or own[0]['owner']!=num or own[0]['value']!=candidate['answer']:issues.append('answer-ownership-or-value')
    if len(own)==1 and not any(p['page']==own[0]['page'] and contains(p['box'],own[0]['box']) for p in solutions):
        issues.append('answer-not-in-solution')
    expected=observed['solutionFragments']; actual=[s['id'] for s in solutions]
    if not expected:issues.append('solution-not-observed')
    if set(actual)!=set(x['id'] for x in expected):issues.append('solution-fragments-missing-or-extra')
    elif actual!=[x['id'] for x in sorted(expected,key=lambda x:x['order'])]:issues.append('solution-order')
    for s in expected:
        if not any(a['id']==s['id'] and a['page']==s['page'] and contains(a['box'],s['box']) for a in solutions):issues.append('solution-clipped')
    return sorted(set(issues))


def screen(items):
    out=[];counts=Counter()
    for q in items:
        qr=q['question_regions'];sr=q['solution_regions'];ar=q['answer_region']
        flags=[]
        if len(qr)!=1 or not sr or not ar or q['answer'] is None:category='D'
        elif len(q['source_pages'])>1:category='C'
        elif any(a['kind']=='explanation-continuation' for a in sr):category='B'
        elif len(sr)==1 and len(ar)==1:category='A-candidate'
        else:category='D'
        if category=='A-candidate':
            if 'four-choice-glyphs-unconfirmed' in q['issues']:flags.append('choice-preservation-uncertain')
            if 'answer-glyph-ambiguous' in q['issues']:flags.append('answer-ambiguous')
            if 'missing-number-may-contaminate' in q['issues']:flags.append('missing-number-contamination-risk')
        flags.extend(['source-content-completeness-not-verified','answer-ownership-not-verified',
                      'exam-metadata-not-verified','independent-validator-not-calibrated'])
        out.append(dict(page=q['page'],number=q['number'],category=category,status='REVIEW',reasons=flags))
        counts[category]+=1
    return dict(items=out,counts=dict(counts),approved=0,
                limitations=['A-candidate is a routing hypothesis, not verified A',
                             'partial source observations cannot establish complete content'])
