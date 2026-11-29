"""Group unresolved answer candidates without interpreting flags as truth."""
from v3.source_files import resolve_source
import argparse
import collections
import json
from pathlib import Path
import cv2
from PIL import Image
from v3.survey import layout
from v3.visual import read_gray,read_image,template_hits


def run(source,markers,results,continuations,out):
    if out.exists():raise ValueError('output exists')
    report=json.loads(results.read_text(encoding='utf8')); links=json.loads(continuations.read_text(encoding='utf8'))['links']
    linked={(x['fromPage'],x['fromColumn'],x['fromNumber']) for x in links}
    unresolved=[];counts=collections.Counter()
    for page in report['pages']:
        pending=[q for q in page['regions'] if not q['answerCandidates']]
        if not pending:continue
        image=read_image(resolve_source(source, page['file']));gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY);h,w=gray.shape
        pil=Image.fromarray(cv2.cvtColor(image,cv2.COLOR_BGR2RGB));info=layout(pil);pil.close()
        gutter=info['gutter'] if info['columns']==2 else .5
        labels=template_hits(gray,read_gray(markers/'answer-label.png'),.75)
        for q in pending:
            number=q['number'];col=q['col'];top=q['numberBox'][1]
            following=[z for z in page['regions'] if z['col']==col and z['numberBox'][1]>top]
            end=following[0]['numberBox'][1] if following else .94
            left,right=(0,gutter) if col==0 else (gutter,1)
            nearby=[m for m in labels if left<=m['box'][0]/w<right and top<m['box'][1]/h<end]
            flags=[]
            if (page['index'],col,number) in linked:flags.append('continuation-answer-candidate')
            if not nearby:flags.append('no-label-candidate-in-interval')
            else:flags.append('unassigned-label-candidate-in-interval')
            if q['explanationCandidate'] is None:flags.append('explanation-marker-missing')
            if not following:flags.append('last-in-column')
            counts.update(flags)
            unresolved.append(dict(page=page['index'],file=page['file'],number=number,col=col,
                flags=flags,nearbyLabelCount=len(nearby),status='review'))
    result=dict(cases=unresolved,counts=dict(counts),limitations=['flags are overlapping hypotheses, not source-confirmed causes',
        'label-only match can be false','ownership and glyph recognition remain unverified'])
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('source','markers','results','continuations','output'):p.add_argument(name,type=Path)
    a=p.parse_args();r=run(a.source,a.markers,a.results,a.continuations,a.output)
    print(json.dumps(dict(cases=len(r['cases']),counts=r['counts']),ensure_ascii=False))


if __name__=='__main__':main()
