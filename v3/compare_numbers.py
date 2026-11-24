"""Compare page-local question-number multisets against a prior reference."""
import argparse
import collections
import json
from pathlib import Path


def compare(reference, results, pages=None):
    truth=collections.defaultdict(collections.Counter)
    for q in reference['questions']:
        if pages is None or q['page'] in pages: truth[q['page']][int(q['number'])]+=1
    predicted=collections.defaultdict(collections.Counter)
    for page in results['pages']:
        if pages is None or page['index'] in pages:
            predicted[page['index']].update(q['number'] for q in page['numbers'])
    matches=misses=false=0; findings=[]
    for page in sorted(set(truth)|set(predicted)):
        good=truth[page]&predicted[page]; missing=truth[page]-predicted[page]; extra=predicted[page]-truth[page]
        matches+=sum(good.values());misses+=sum(missing.values());false+=sum(extra.values())
        if missing or extra: findings.append(dict(page=page,missing=list(missing.elements()),extra=list(extra.elements())))
    return dict(reference=sum(sum(q.values()) for q in truth.values()),matches=matches,missing=misses,falsePositive=false,
                precision=matches/(matches+false) if matches+false else None,
                recall=matches/(matches+misses) if matches+misses else None,findings=findings)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('reference',type=Path);p.add_argument('results',type=Path)
    p.add_argument('--first',type=int,default=322);p.add_argument('--last',type=int,default=350);p.add_argument('--output',type=Path)
    p.add_argument('--exclude',type=int,nargs='*',default=[])
    a=p.parse_args(); ref=json.loads(a.reference.read_text(encoding='utf8')); result=json.loads(a.results.read_text(encoding='utf8'))
    result=compare(ref,result,set(range(a.first,a.last+1))-set(a.exclude))
    text=json.dumps(result,ensure_ascii=False,indent=2)
    if a.output:
        if a.output.exists(): raise ValueError('output already exists')
        a.output.write_text(text,encoding='utf8')
    print(text)


if __name__=='__main__': main()
