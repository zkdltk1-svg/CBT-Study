"""Source-ink comparison of frozen reviewed cases, including nonrectangular splits."""
from v3.source_files import resolve_source
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image
from v3.check_continuation_regression import pixels


def compare_regions(case, areas, source):
    errors=[]
    expected=case['expectedRegions']
    files={a['source']:a['page'] for a in expected+areas}
    for filename,page in files.items():
        with Image.open(resolve_source(source, filename)) as im:
            gray=np.asarray(im.convert('L'));h,w=gray.shape
            ref=np.zeros((h,w),dtype=bool);actual=ref.copy();tolerant=ref.copy();forbidden=ref.copy()
            for regions,mask in [(expected,ref),(areas,actual)]:
                for area in regions:
                    if area['source']!=filename:continue
                    x,y,r,b=pixels(area['box'],im.size);mask[y:b,x:r]=True
                    if mask is actual:tolerant[max(0,y-2):min(h,b+2),max(0,x-2):min(w,r+2)]=True
            for area in case.get('forbidden',[]):
                if area['page']==page:
                    x,y,r,b=pixels(area['box'],im.size);forbidden[y:b,x:r]=True
            ink=gray<175
            needed=ref & ink & ~forbidden
            missing=int((needed & ~tolerant).sum())
            if missing>max(4,int(needed.sum()*.001)):errors.append(f'missing-source-ink:{filename}:{missing}')
            if int((actual & forbidden & ink).sum())>4:errors.append(f'foreign-content:{filename}')
    # Disjoint pieces must remain in page/column/vertical reading order.
    keys=[(a['page'],int((a['box'][0]+a['box'][2])/2>.5),a['box'][1]) for a in areas]
    if keys!=sorted(keys):errors.append('fragment-order')
    return errors


def run(truth_path,batch):
    truth=json.loads(truth_path.read_text(encoding='utf8'));source=Path(truth['sourceDirectory'])
    for name,digest in truth['sourceSha256'].items():
        if hashlib.sha256((resolve_source(source, name)).read_bytes()).hexdigest()!=digest:
            raise ValueError(f'source hash changed: {name}')
    results=[]
    for case in truth['cases']+truth.get('numberEffects',[]):
        base=batch/case['folder'];path=base/'quality/ownership.json'
        if not path.exists():path=base/'overlap/ownership.json'
        data=json.loads(path.read_text(encoding='utf8'))
        q=next(q for q in data['questions'] if q['number']==case['number'])
        errors=compare_regions(case,q['solution_regions'],source)
        if case.get('expectedQuestionRegions'):
            errors += compare_regions(dict(expectedRegions=case['expectedQuestionRegions'],
                forbidden=case.get('questionForbidden',[])),q['question_regions'],source)
        audit=q.get('answerAudit',{})
        if case['answerOutcome']=='warning':
            if audit.get('acceptedValue') is not None or not any(w['code']=='answer-glyph-disagreement' for w in q.get('qualityWarnings',[])):
                errors.append('missing-glyph-disagreement-warning')
            if not any(e.get('interior',{}).get('value')==case['printedAnswer'] for e in audit.get('candidates',[]) if e.get('interior')):
                errors.append('printed-alternative-not-preserved')
        elif q['answer']!=case['printedAnswer']:
            errors.append('answer-mismatch')
        if case.get('requireAcceptedAnswer') and audit.get('acceptedValue')!=case['printedAnswer']:
            errors.append('recovery-not-supported-by-audit')
        payload=json.loads((base/'candidate-bank/manifest.json').read_text(encoding='utf8'))
        exported=next(item for item in payload['questions'] if item['number']==case['number'])
        if exported.get('qualityWarnings',[])!=q.get('qualityWarnings',[]) or exported.get('qualityHistory',[])!=q.get('qualityHistory',[]):
            errors.append('diagnostics-not-exported')
        if exported.get('recoveryHistory',[])!=q.get('recoveryHistory',[]):
            errors.append('recovery-history-not-exported')
        actual_pages={q['page']}|{a['page'] for key in ('question_regions','solution_regions','answer_region') for a in q[key]}
        if set(exported.get('sourcePages',[]))!=actual_pages:
            errors.append('source-page-provenance-mismatch')
        for field,key in [('questionImages','question_regions'),('solutionImages','solution_regions')]:
            if len(exported[field])!=len(q[key]):errors.append('export-count')
            for entry,area in zip(exported[field],q[key]):
                path=base/'candidate-bank'/entry['path']
                with Image.open(path) as im,Image.open(resolve_source(source, area['source'])) as original:
                    box=pixels(area['box'],original.size)
                    if (entry['pixelBox']!=box or not np.array_equal(np.asarray(im),np.asarray(original.crop(box)))
                            or hashlib.sha256(path.read_bytes()).hexdigest()!=entry['sha256']):
                        errors.append('source-pixel-or-hash-mismatch')
        results.append(dict(sitting=case['folder'],number=case['number'],outcome=case['answerOutcome'],errors=errors,passed=not errors))
    return dict(scope=truth['scope'],total=len(results),passed=sum(r['passed'] for r in results),results=results)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('truth',type=Path);p.add_argument('batch',type=Path);p.add_argument('--output',type=Path)
    args=p.parse_args();result=run(args.truth,args.batch)
    if args.output:
        with args.output.open('x',encoding='utf8') as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps(result,ensure_ascii=False))
    raise SystemExit(0 if result['passed']==result['total'] else 1)


if __name__=='__main__':main()
