"""Package explicitly source-reviewed V3 crops as a separate CBT sample.

This path never performs automatic approval; review decisions must already exist.
"""
from v3.source_files import resolve_source
import argparse
import hashlib
import io
import json
import uuid
import zipfile
from pathlib import Path
from PIL import Image,ImageChops


def sha(data):return hashlib.sha256(data).hexdigest()


def export(source,folder,decisions_path,output):
    source=source.resolve();folder=folder.resolve();output=output.resolve()
    if output.exists():raise ValueError('output already exists')
    if source==output or source in output.parents:raise ValueError('output inside source forbidden')
    decisions=json.loads(decisions_path.read_text(encoding='utf8'))
    if decisions.get('finalStatus')!='REVIEWED_PASS' or decisions.get('autoApproved') is not False:
        raise ValueError('explicit source review decisions required')
    records=json.loads((folder/'ownership.json').read_text(encoding='utf8'))
    if records.get('questionTopPadding')!=.012 or records.get('answerBottomPadding')!=.002:
        raise ValueError('reviewed extraction configuration differs')
    candidates={(q['page'],q['number']):q for q in records['questions']}
    target=decisions['answers']; keys={(x['page'],x['number']) for x in target}
    if len(keys)!=len(target) or not target:raise ValueError('empty or duplicate review decisions')
    bank_id=str(uuid.uuid5(uuid.NAMESPACE_URL,'cbt-v35-source-reviewed-2022-04-24-development'))
    bank=dict(format=1,id=bank_id,version=1,title='2022-04-24 소방설비기사 전기 · 원본대조 진단 23문항',
              pdfId='jpg-source-reviewed-development-sample',questions=[],hashes={})
    payload={};source_hashes={}
    for d in target:
        q=candidates[(d['page'],d['number'])]
        if q['answer']!=d['answer'] or len(q['question_regions'])!=1 or len(q['solution_regions'])!=1:
            raise ValueError('reviewed answer or geometry differs')
        n=q['number'];subject='소방원론' if n<=20 else '소방전기일반' if n<=40 else '소방관계법규'
        uid=str(uuid.uuid5(uuid.UUID(bank_id),f"{q['page']}:{n}"));refs={};provenance=[]
        for kind,field in [('question_regions','images'),('solution_regions','explanations')]:
            refs[field]=[]
            for idx,area in enumerate(q[kind]):
                original=(resolve_source(source, area['source'])).resolve();crop=(folder/area['reviewCrop']).resolve()
                if source not in original.parents or folder not in crop.parents:raise ValueError('source path outside input')
                image_bytes=crop.read_bytes()
                with Image.open(original) as im, Image.open(io.BytesIO(image_bytes)) as actual:
                    cut=im.crop(tuple(area['originalPixelBox'])).convert('RGB')
                    if actual.size!=cut.size or ImageChops.difference(actual.convert('RGB'),cut).getbbox():
                        raise ValueError('crop differs from original source')
                source_hashes.setdefault(area['source'],sha(original.read_bytes()))
                name=f'images/{uid}-{field}-{idx}.png';payload[name]=image_bytes
                bank['hashes'][name]=sha(image_bytes);refs[field].append(name)
                provenance.append(dict(kind=field,sourceFile=area['source'],sourceSha256=source_hashes[area['source']],
                                       page=area['page'],pixelBox=area['originalPixelBox']))
        bank['questions'].append(dict(id=uid,rev=1,number=n,certificate='소방설비기사(전기)',
            year=decisions['year'],round=decisions['round'],subject=subject,page=q['page'],bookPage='',
            type='choice',options=[1,2,3,4],text='',tags=[],status='ready',reasons=[],
            answer=dict(kind='single',ids=[d['answer']],page=q['page']),
            images=refs['images'],explanations=refs['explanations'],sourcePages=[q['page']],explanationPages=[q['page']],
            provenance=dict(validationStatus='REVIEWED_PASS',automaticApproval=False,
                reviewer='codex-source-comparison',originalExtraction='NEEDS_FIX' if n in decisions['originalNeedsFix'] else 'REVIEWED_PASS',
                correction='uniform-algorithm-boundary-padding',areas=provenance)))
    data=json.dumps(bank,ensure_ascii=False,separators=(',',':')).encode('utf8')
    output.parent.mkdir(parents=True,exist_ok=True)
    # Exclusive creation avoids replacing existing banks or user records.
    with output.open('xb') as stream:
        with zipfile.ZipFile(stream,'w',zipfile.ZIP_STORED) as archive:
            for name,image in payload.items():archive.writestr(name,image)
            archive.writestr('bank.json',data);archive.writestr('bank.sha256',sha(data))
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None:raise ValueError('archive integrity failure')
    return dict(questions=len(bank['questions']),automaticApproved=0,reviewedPass=len(bank['questions']),sha256=sha(output.read_bytes()))


def main():
    p=argparse.ArgumentParser()
    for name in ('source','folder','decisions','output'):p.add_argument(name,type=Path)
    a=p.parse_args();print(json.dumps(export(a.source,a.folder,a.decisions,a.output),ensure_ascii=False))


if __name__=='__main__':main()
