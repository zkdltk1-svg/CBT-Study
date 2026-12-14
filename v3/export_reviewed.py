"""Package explicitly source-reviewed V3 crops as a separate CBT sample.

This path never performs automatic approval; review decisions must already exist.
"""
from v3.release_checks import (ReviewSources, confirm_metadata, publish, check_exam, checked_pixels, check_order, check_overlap,
                               content, indexed, item_key, printed, reviewer, subject_name)
import argparse
import hashlib
import io
import json
import uuid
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
    season = check_exam(decisions['year'], decisions['round'])
    candidates = indexed(records['questions'])
    originals = ReviewSources(source)
    target=decisions['answers']; keys={(x['page'],x['number']) for x in target}
    if len(keys)!=len(target) or len({n for _,n in keys})!=len(target) or not target:raise ValueError('empty or duplicate review decisions')
    bank_id=str(uuid.uuid5(uuid.NAMESPACE_URL,'cbt-v35-source-reviewed-2022-04-24-development'))
    bank=dict(format=1,id=bank_id,version=1,title='2022-04-24 소방설비기사 전기 · 원본대조 진단 23문항',
              pdfId='jpg-source-reviewed-development-sample',questions=[],hashes={})
    payload={};source_hashes={}
    for d in target:
        key = item_key(d)
        if key not in candidates:
            raise ValueError('unknown question')
        q = candidates[key]
        printed(d.get('answer'))
        printed(q.get('answer'))
        originals.begin()
        rectangles = dict(images=[], explanations=[])
        if q['answer']!=d['answer'] or len(q['question_regions'])!=1 or len(q['solution_regions'])!=1:
            raise ValueError('reviewed answer or geometry differs')
        n = q['number']
        if not 1 <= n <= 80:
            raise ValueError('unsupported number for fire-electric sitting')
        legacy_subject = ('소방원론', '소방전기일반', '소방관계법규', '소방전기시설의 구조 및 원리')[(n-1)//20]
        subject = subject_name(d.get('subject', q.get('subject', legacy_subject)))
        for record in (q, d, decisions):
            confirm_metadata(record, decisions['year'], season, subject)
        if q['question_regions'][0]['page'] != q['page']:
            raise ValueError('question page mismatch')
        answer_page = q['solution_regions'][0]['page']
        if 'answer_region' in q:
            answers = q['answer_region']
            if (len(answers) != 1 or answers[0].get('page') != answer_page
                    or answers[0].get('value', q['answer']) != d['answer']
                    or answers[0].get('source') != q['solution_regions'][0]['source']):
                raise ValueError('answer ownership mismatch')
        uid=str(uuid.uuid5(uuid.UUID(bank_id),f"{q['page']}:{n}"));refs={};provenance=[]
        for kind,field in [('question_regions','images'),('solution_regions','explanations')]:
            refs[field]=[]
            for idx,area in enumerate(q[kind]):
                check_order(area, idx, 0)
                crop = (folder / area['reviewCrop']).resolve()
                if folder not in crop.parents:
                    raise ValueError('review crop outside work folder')
                image_bytes = crop.read_bytes()
                name = area['source']
                expected = [area.get('sourceSha256'), decisions.get('sourceHashes', {}).get(name)]
                with originals.image(name, *expected) as im, Image.open(io.BytesIO(image_bytes)) as actual:
                    px = checked_pixels(area, im.size)
                    rectangles[field].append((name, px))
                    cut = im.crop(px).convert('RGB')
                    content(cut)
                    if (actual.format != 'PNG' or actual.size != cut.size or
                            ImageChops.difference(actual.convert('RGB'), cut).getbbox()):
                        raise ValueError('crop differs from original source')
                source_hashes[name] = originals.hashes[name]
                name=f'images/{uid}-{field}-{idx}.png';payload[name]=image_bytes
                bank['hashes'][name]=sha(image_bytes);refs[field].append(name)
                provenance.append(dict(kind=field,order=idx,sourceFile=area['source'],sourceSha256=source_hashes[area['source']],
                                       page=area['page'],pixelBox=px))
        check_overlap(rectangles)
        bank['questions'].append(dict(id=uid,rev=1,number=n,certificate='소방설비기사(전기)',
            year=decisions['year'],round=decisions['round'],subject=subject,page=q['page'],bookPage='',
            type='choice',options=[1,2,3,4],text='',tags=[],status='ready',reasons=[],
            answer=dict(kind='single',ids=[d['answer']],page=answer_page),
            images=refs['images'],explanations=refs['explanations'],sourcePages=[q['page']],explanationPages=[answer_page],
            provenance=dict(validationStatus='REVIEWED_PASS',automaticApproval=False,
                reviewer=reviewer(d) or reviewer(decisions),originalExtraction='NEEDS_FIX' if n in decisions['originalNeedsFix'] else 'REVIEWED_PASS',
                correction='uniform-algorithm-boundary-padding',areas=provenance)))
    checksum = publish(output, originals, bank, payload)
    return dict(questions=len(bank['questions']),automaticApproved=0,reviewedPass=len(bank['questions']),sha256=checksum)


def main():
    p=argparse.ArgumentParser()
    for name in ('source','folder','decisions','output'):p.add_argument(name,type=Path)
    a=p.parse_args();print(json.dumps(export(a.source,a.folder,a.decisions,a.output),ensure_ascii=False))


if __name__=='__main__':main()
