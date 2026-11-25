"""Compare locked, independently recorded small reference with V3 candidates."""
import argparse
import json
from pathlib import Path
from v3.screen_a import screen


def run(reference,ownership,output):
    if output.exists():raise ValueError('output already exists')
    truth=json.loads(reference.read_text(encoding='utf8'))
    if not truth.get('createdBeforeV34Algorithm'):raise ValueError('reference not locked before algorithm')
    candidates=json.loads(ownership.read_text(encoding='utf8'))['questions']
    screening=screen(candidates)
    by_key={(q['page'],q['number']):q for q in candidates}
    classes={(q['page'],q['number']):q for q in screening['items']}
    rows=[]
    for target in truth['items']:
        key=(target['page'],target['number']);q=by_key.get(key); category=classes.get(key)
        rows.append(dict(page=key[0],number=key[1],expectedAnswer=target['printedAnswer'],
             detected=bool(q),answer=q['answer'] if q else None,
             answerMatches=bool(q and q['answer']==target['printedAnswer']),
             category=category['category'] if category else None,
             status=category['status'] if category else 'NOT_DETECTED'))
    result=dict(items=rows,screen=screening,referenceCount=len(rows),
         numberMatches=sum(r['detected'] for r in rows),answerMatches=sum(r['answerMatches'] for r in rows),
         approved=0,scope='3 independent A-type answer spot checks only; geometry is approximate and not evaluated')
    output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    return result


def main():
    p=argparse.ArgumentParser();p.add_argument('reference',type=Path);p.add_argument('ownership',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args();r=run(a.reference,a.ownership,a.output)
    print(json.dumps({k:r[k] for k in ('referenceCount','numberMatches','answerMatches','approved','scope')},ensure_ascii=False))


if __name__=='__main__':main()
