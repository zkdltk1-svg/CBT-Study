"""Export individually source-reviewed experimental candidate regions."""
from v3.source_files import resolve_source
import argparse
import hashlib
import io
import json
import uuid
import zipfile
from pathlib import Path
from PIL import Image


def sha(data):return hashlib.sha256(data).hexdigest()


def export(source,adaptive,decisions,output):
    source=source.resolve();output=output.resolve()
    if output.exists() or source==output or source in output.parents:raise ValueError('output exists or inside source')
    a=json.loads(adaptive.read_text(encoding='utf8'));d=json.loads(decisions.read_text(encoding='utf8'))
    if d['review']!='REVIEWED_PASS' or d['autoApproved'] is not False:raise ValueError('explicit review required')
    index={(q['page'],q['number']):q for q in a['questions']}
    uid=str(uuid.uuid5(uuid.NAMESPACE_URL,d.get('idSeed','cbt-v36-reviewed-2022-09-14-sample')))
    bank=dict(format=1,id=uid,version=1,title=d.get('title','2022-09-14 소방설비기사 전기 · 원본대조 3문항'),
              pdfId='jpg-reviewed-v36',questions=[],hashes={}); payload={};seen=set()
    for r in d['items']:
        key=(r['page'],r['number'])
        if key in seen:raise ValueError('duplicate reviewed item')
        seen.add(key);q=index[key]
        if q['answer']!=r['answer'] or q['answerEvidence']['reason']!='single-candidate-not-verified':
            raise ValueError('candidate answer mismatch or ambiguous')
        src=(resolve_source(source, q['source'])).resolve()
        if source not in src.parents:raise ValueError('source path outside input')
        sourcehash=sha(src.read_bytes());item_id=str(uuid.uuid5(uuid.UUID(uid),f'{key[0]}:{key[1]}'))
        refs={};coords=[]
        with Image.open(src) as im:
            for field,boxkey in [('images','questionBox'),('explanations','solutionBox')]:
                box=q[boxkey]
                if not (0<=box[0]<box[2]<=1 and 0<=box[1]<box[3]<=1):raise ValueError('invalid box')
                px=[round(box[i]*(im.width if i%2==0 else im.height)) for i in range(4)]
                crop=im.crop(tuple(px));data=io.BytesIO();crop.save(data,format='PNG');crop.close();blob=data.getvalue()
                name=f'images/{item_id}-{field}-0.png';payload[name]=blob;refs[field]=[name]
                bank['hashes'][name]=sha(blob);coords.append(dict(kind=field,sourceFile=q['source'],sourceSha256=sourcehash,page=q['page'],pixelBox=px))
        bank['questions'].append(dict(id=item_id,rev=1,number=r['number'],certificate='소방설비기사(전기)',
            year=d['year'],round=d['round'],subject=r['subject'],page=q['page'],bookPage='',type='choice',
            options=[1,2,3,4],text='',tags=[],status='ready',reasons=[],
            answer=dict(kind='single',ids=[r['answer']],page=q['page']),images=refs['images'],explanations=refs['explanations'],
            sourcePages=[q['page']],explanationPages=[q['page']],
            provenance=dict(validationStatus='REVIEWED_PASS',automaticApproval=False,reviewer='codex-source-comparison',areas=coords)))
    data=json.dumps(bank,ensure_ascii=False,separators=(',',':')).encode('utf8')
    output.parent.mkdir(parents=True,exist_ok=True)
    with output.open('xb') as stream:
        with zipfile.ZipFile(stream,'w',zipfile.ZIP_STORED) as z:
            for name,blob in payload.items():z.writestr(name,blob)
            z.writestr('bank.json',data);z.writestr('bank.sha256',sha(data))
    with zipfile.ZipFile(output) as z:
        if z.testzip():raise ValueError('corrupt ZIP')
    return dict(questions=len(bank['questions']),reviewedPass=len(bank['questions']),autoPass=0,sha256=sha(output.read_bytes()))


def main():
    p=argparse.ArgumentParser()
    for name in ('source','adaptive','decisions','output'):p.add_argument(name,type=Path)
    a=p.parse_args();print(json.dumps(export(a.source,a.adaptive,a.decisions,a.output),ensure_ascii=False))


if __name__=='__main__':main()
