"""Compare proposed boundaries to previously reviewed source-derived crops."""
from v3.source_files import resolve_source
import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image


def compare(source,baseline,adaptive,decisions):
    old={(q['page'],q['number']):q for q in baseline['questions']}
    new={(q['page'],q['number']):q for q in adaptive['questions']}; rows=[]
    for reviewed in decisions['answers']:
        key=(reviewed['page'],reviewed['number']);a=old[key];b=new.get(key)
        if b is None:
            rows.append(dict(page=key[0],number=key[1],status='missing'));continue
        box=a['question_regions'][0]['box'];p=b['questionBox']
        with Image.open(resolve_source(source, a['source'])) as im:
            gray=np.asarray(im.convert('L'));h,w=gray.shape
            y0=round(min(box[1],p[1])*h);y1=round(max(box[1],p[1])*h)
            x0=round(box[0]*w);x1=round(box[2]*w)
            ink=int((gray[y0:y1,x0:x1]<180).sum())
        rows.append(dict(page=key[0],number=key[1],oldTop=box[1],newTop=p[1],
             changedBandDarkPixels=ink,direction='removed' if p[1]>box[1] else 'added' if p[1]<box[1] else 'same',
             oldSolutionEnd=a['solution_regions'][0]['box'][3],newSolutionEnd=b['solutionBox'][3],
             status='review' if ink else 'no-dark-pixel-change-in-top-band'))
    return dict(items=rows,reviewed=len(rows),missing=sum(x['status']=='missing' for x in rows),
                changedBandsWithDarkPixels=sum(x.get('changedBandDarkPixels',0)>0 for x in rows),
                caveat='dark-pixel comparison is not a complete original-image review')


def main():
    p=argparse.ArgumentParser()
    for name in ('source','baseline','adaptive','decisions','output'):p.add_argument(name,type=Path)
    a=p.parse_args()
    if a.output.exists():raise ValueError('output exists')
    read=lambda f:json.loads(f.read_text(encoding='utf8'))
    result=compare(a.source,read(a.baseline),read(a.adaptive),read(a.decisions))
    a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({k:result[k] for k in ('reviewed','missing','changedBandsWithDarkPixels')},ensure_ascii=False))


if __name__=='__main__':main()
