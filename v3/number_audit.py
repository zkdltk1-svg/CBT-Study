"""Bounded visual retries between observed numbers, with explicit missing records."""
from v3.source_files import resolve_source
from collections import Counter
import copy
import re

from PIL import Image
from v3.survey import layout
from v3.visual import read_image, load_templates, detect_numbers, detect_regions, sequence_findings


def expected_numbers(exam):
    match = re.fullmatch(r'\s*(\d+)\s*-\s*(\d+)\s*', exam.get('numberRangePrinted', ''))
    if not match:
        return []
    first, last = map(int, match.groups())
    return list(range(first, last+1)) if 0 < first <= last and last-first < 1000 else []


def observations(pages):
    return sorted([dict(n, page=p['index'], source=p['file']) for p in pages for n in p['numbers']],
                  key=lambda n:(n['page'],n['col'],n['box'][1]))


def inspect_numbers(pages, expected):
    found = observations(pages)
    counts = Counter(n['number'] for n in found)
    return dict(missing=[n for n in expected if not counts[n]],
        duplicates=[dict(number=n, locations=[q for q in found if q['number']==n])
                    for n,c in sorted(counts.items()) if c>1],
        unexpected=[q for q in found if q['number'] not in expected] if expected else [],
        orderAnomalies=[dict(previous=a, following=b) for a,b in zip(found,found[1:])
                        if b['number'] < a['number']])


def retry(source, markers, templates, pages, exam):
    pages = copy.deepcopy(pages)
    indexed = {p['index']:p for p in pages}
    expected = expected_numbers(exam)
    before = inspect_numbers(pages, expected)
    history, warnings = [], []
    if not expected:
        return pages, dict(before=before, after=before, history=[], warnings=[
            dict(code='expected-number-range-unavailable', stage='number-inventory')])
    detector = load_templates(templates) if (templates/'manifest.json').exists() else None
    found = observations(pages)
    images, layouts, windows = {}, {}, {}
    for number in before['missing']:
        lower = [n for n in found if n['number'] < number]
        upper = [n for n in found if n['number'] > number]
        left = max(lower,key=lambda n:n['number']) if lower else None
        right = min(upper,key=lambda n:n['number']) if upper else None
        lo = (left['page'],left['col'],left['box'][3]) if left else (exam['startIndex'],0,.08)
        hi = (right['page'],right['col'],right['box'][1]) if right else (exam['endBeforeNextHeading'],1,.94)
        gap = (right['number'] if right else expected[-1]+1) - (left['number'] if left else expected[0]-1)-1
        attempt = dict(number=number, stage='bounded-number-retry', between=[left,right],
                       expectedSpan=dict(start=lo,end=hi),searchWindows=[])
        history.append(attempt)
        if any(anchor and sum(n['number']==anchor['number'] for n in found)!=1 for anchor in (left,right)):
            attempt['reason']='ambiguous-neighbour-number'
            continue
        if lo >= hi or hi[0]-lo[0] > 2 or gap > 6:
            attempt['reason'] = 'ambiguous-or-too-wide-search-window'
            continue
        for page in range(lo[0],hi[0]+1):
            if page not in indexed:
                attempt['reason'] = 'source-page-not-in-survey'
                continue
            if page not in images:
                path=(resolve_source(source, indexed[page]['file'])).resolve()
                if source.resolve() not in path.parents:
                    raise ValueError('source path escapes input')
                images[page]=read_image(path)
                with Image.fromarray(images[page]) as im:
                    layouts[page]=layout(im)
            info=layouts[page]
            if info['columns'] != 2:
                attempt['reason']='ambiguous-column-layout'
                continue
            for col in (0,1):
                slot=(page,col)
                if not lo[:2] <= slot <= hi[:2]:
                    continue
                top=lo[2] if slot==lo[:2] else .08
                bottom=hi[2] if slot==hi[:2] else .94
                x0,x1=(0,info['gutter']) if col==0 else (info['gutter'],1)
                if bottom <= top:
                    continue
                box=[x0,top,x1,bottom]
                attempt['searchWindows'].append(dict(page=page,column=col,source=indexed[page]['file'],box=box))
                windows.setdefault(page,[]).append(box)
    detected={}
    if detector is not None:
        for p,boxes in windows.items():
            groups=[]
            # Bounded contrast retry for pale/broken ink; the digit error limit
            # is unchanged. Threshold agreement is not independent evidence.
            for level in (150,175,200):
                for hit in detect_numbers(images[p],detector,max_error=.17,search_windows=boxes,threshold=level):
                    group=next((g for g in groups if g[0]['col']==hit['col'] and
                        abs(g[0]['box'][0]-hit['box'][0])<.01 and abs(g[0]['box'][1]-hit['box'][1])<.006),None)
                    hit['contrastThreshold']=level
                    if group is None:groups.append([hit])
                    else:group.append(hit)
            detected[p]=[]
            for group in groups:
                # Any conflicting number at the same position blocks recovery.
                values={h['number'] for h in group}
                if len(values)==1:
                    best=min(group,key=lambda h:sum(g['error'] for g in h['glyphs']))
                    best['contrastAttempts']=[h['contrastThreshold'] for h in group]
                    detected[p].append(best)
    changed=set()
    for attempt in history:
        number=attempt['number'];matches=[]
        for window in attempt['searchWindows']:
            for hit in detected.get(window['page'],[]):
                l,t,r,b=window['box'];x,y,xx,yy=hit['box']
                if hit['number']==number and hit['col']==window['column'] and t<=y<yy<=b:
                    record=dict(hit,page=window['page'],source=window['source'])
                    if record not in matches:matches.append(record)
        attempt['candidates']=matches
        if len(matches)==1 and not attempt.get('reason'):
            hit=matches[0]
            # Two independent glyph components must support the observed value;
            # sequence expectation only bounds the search, never supplies ink.
            if len(hit.get('glyphs',[]))==2 and all(g['margin']>0 for g in hit['glyphs']):
                hit=copy.deepcopy(hit);page=hit.pop('page');hit.pop('source')
                hit['retry']='bounded-neighbour-visual-evidence'
                indexed[page]['numbers'].append(hit);changed.add(page)
                attempt['outcome']='recovered-visual-number'
                continue
        attempt['outcome']='unresolved'
        warnings.append(dict(code='number-missing',number=number,stage='number-detection',
            locations=attempt['searchWindows'],expectedSpan=attempt['expectedSpan'],reason=attempt.get('reason') or (
                'number-templates-unavailable' if detector is None else
                'multiple-visual-candidates' if len(matches)>1 else 'no-unique-visual-evidence')))
    for page in changed:
        p=indexed[page]
        p['numbers'].sort(key=lambda n:(n['col'],n['box'][1]))
        p['regions']=detect_regions(images[page],p['numbers'],markers)
        p['sequenceFindings']=sequence_findings(p['numbers'])
    after=inspect_numbers(pages,expected)
    for code,key in [('duplicate-number','duplicates'),('number-order-anomaly','orderAnomalies'),('unexpected-number','unexpected')]:
        warnings.extend(dict(code=code,stage='number-inventory',evidence=item) for item in after[key])
    return pages,dict(expected=expected,before=before,after=after,history=history,warnings=warnings)
