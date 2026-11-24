import re


def analyze(rows,info,questions):
    text=' '.join(r['text'] for r in rows)
    if info['ink']<.002:category='blank-candidate'
    elif any(s in text for s in ('목차','CONTENTS','차례')) and info['page']<50:category='contents-candidate'
    elif info['page']<=3:category='cover-candidate'
    elif any(s in text for s in ('광고','구매','할인','수강신청')) and not questions:category='advertisement-candidate'
    elif questions:category='question-candidate'
    elif any(s in text for s in ('해설','해답','정답')):category='explanation-candidate'
    else:category='learning-or-other-unverified'
    return dict(pageClass=category,mathDensity=len(re.findall(r'[=∑√Ωπ∫]|\d\s*[×÷]',text)),
        tableCandidate=sum('전압' in r['text'] or '구분' in r['text'] for r in rows),
        subquestionCandidate=sum(bool(re.match(r'\s*[(（]?\d+[)）]',r['text'])) for r in rows),
        examTransition=any(re.search(r'20\d{2}.*\d\s*회|\d{2}[.]\s*\d{2}[.].*시행',r['text']) for r in rows[:15]),
        subjectTransition=any('과목' in r['text'] for r in rows),
        continuationCandidate=any(q.get('provenance',{}).get('continuationPossible') for q in questions),
        classificationVerified=False)


def enrich_representatives(profile):
    selected=set(profile['representatives']);pages=profile['pages']
    # All-page semantic survey adds difficult cases to visual strata, never first pages only.
    for feature in ('mathDensity','tableCandidate','subquestionCandidate','examTransition','subjectTransition','continuationCandidate'):
        ranked=sorted(pages,key=lambda p:p.get(feature,0),reverse=True)
        selected.update(p['page'] for p in ranked[:3] if p.get(feature,0))
    selected.update(p['page'] for p in pages if p.get('pageClass')=='explanation-candidate' and p['page']%50==0)
    profile['representatives']=sorted(selected)
    profile['representativeSelection']='whole-book visual strata plus semantic high-complexity cases; provisional classifications'
