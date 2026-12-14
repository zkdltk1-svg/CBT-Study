"""Export individually source-reviewed experimental candidate regions."""
from v3.release_checks import (ReviewSources, confirm_metadata, publish, check_exam, checked_pixels, check_overlap,
                               content, indexed, item_key, printed, reviewer, subject_name)
import argparse
import hashlib
import io
import json
import uuid
from pathlib import Path


def sha(data):return hashlib.sha256(data).hexdigest()


def export(source,adaptive,decisions,output):
    source=source.resolve();output=output.resolve()
    if output.exists() or source==output or source in output.parents:raise ValueError('output exists or inside source')
    a=json.loads(adaptive.read_text(encoding='utf8'));d=json.loads(decisions.read_text(encoding='utf8'))
    if d['review']!='REVIEWED_PASS' or d['autoApproved'] is not False:raise ValueError('explicit review required')
    if not d.get('items'):
        raise ValueError('empty review')
    season = check_exam(d['year'], d['round'])
    index = indexed(a['questions'])
    originals = ReviewSources(source)
    uid=str(uuid.uuid5(uuid.NAMESPACE_URL,d.get('idSeed','cbt-v36-reviewed-2022-09-14-sample')))
    bank=dict(format=1,id=uid,version=1,title=d.get('title','2022-09-14 소방설비기사 전기 · 원본대조 3문항'),
              pdfId='jpg-reviewed-v36',questions=[],hashes={}); payload={};seen=set()
    for r in d['items']:
        key = item_key(r)
        subject_name(r.get('subject'))
        printed(r.get('answer'))
        if key not in index or any(n == key[1] for _, n in seen):
            raise ValueError('missing or duplicate question')
        seen.add(key);q=index[key]
        if q['answer']!=r['answer'] or q['answerEvidence']['reason']!='single-candidate-not-verified':
            raise ValueError('candidate answer mismatch or ambiguous')
        printed(q['answer'])
        for record in (q, r, d):
            confirm_metadata(record, d['year'], season, r['subject'])
        expected = [row.get('sourceSha256') for row in (r, q)]
        expected.append(d.get('sourceHashes', {}).get(q['source']))
        if not any(expected):
            raise ValueError('reviewed source hash required')
        if not (reviewer(r) or reviewer(d)):
            raise ValueError('reviewer required')
        originals.begin()
        originals.read(q['source'], *expected)
        sourcehash = originals.hashes[q['source']]
        item_id = str(uuid.uuid5(uuid.UUID(uid),f'{key[0]}:{key[1]}'))
        rectangles = dict(images=[], explanations=[])
        refs={};coords=[]
        with originals.image(q['source'],sourcehash) as im:
            for field,boxkey in [('images','questionBox'),('explanations','solutionBox')]:
                px = checked_pixels(dict(box=q[boxkey]), im.size)
                rectangles[field].append((q['source'], px))
                with im.crop(px) as crop:
                    content(crop)
                    data = io.BytesIO()
                    crop.save(data, format='PNG')
                blob = data.getvalue()
                name=f'images/{item_id}-{field}-0.png';payload[name]=blob;refs[field]=[name]
                bank['hashes'][name]=sha(blob);coords.append(dict(kind=field,order=0,sourceFile=q['source'],sourceSha256=sourcehash,page=q['page'],pixelBox=px))
        check_overlap(rectangles)
        bank['questions'].append(dict(id=item_id,rev=1,number=r['number'],certificate='소방설비기사(전기)',
            year=d['year'],round=d['round'],subject=r['subject'],page=q['page'],bookPage='',type='choice',
            options=[1,2,3,4],text='',tags=[],status='ready',reasons=[],
            answer=dict(kind='single',ids=[r['answer']],page=q['page']),images=refs['images'],explanations=refs['explanations'],
            sourcePages=[q['page']],explanationPages=[q['page']],
            provenance=dict(validationStatus='REVIEWED_PASS',automaticApproval=False,reviewer=reviewer(r) or reviewer(d),areas=coords)))
    checksum = publish(output, originals, bank, payload)
    return dict(questions=len(bank['questions']),reviewedPass=len(bank['questions']),autoPass=0,sha256=checksum)


def main():
    p=argparse.ArgumentParser()
    for name in ('source','adaptive','decisions','output'):p.add_argument(name,type=Path)
    a=p.parse_args();print(json.dumps(export(a.source,a.adaptive,a.decisions,a.output),ensure_ascii=False))


if __name__=='__main__':main()
