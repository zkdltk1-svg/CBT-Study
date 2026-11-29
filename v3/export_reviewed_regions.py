"""Export source-reviewed ownership fragments in their recorded reading order."""
from v3.source_files import resolve_source
import argparse
import hashlib
import io
import json
import re
import uuid
import zipfile
from pathlib import Path

from PIL import Image
from v3.review_binding import approve


def digest(data):
    return hashlib.sha256(data).hexdigest()


def export(source, ownership, review, output, year, version=1, exam_round=None):
    source, output = source.resolve(), output.resolve()
    if output.exists() or source == output or source in output.parents:
        raise ValueError('output exists or is inside source')
    records = json.loads(ownership.read_text(encoding='utf8'))['questions']
    decisions = json.loads(review.read_text(encoding='utf8'))['items']
    index = {(r['page'], r['number']): r for r in records}
    legacy_round = 1 if year == 2021 else 4
    exam_round = legacy_round if exam_round is None else exam_round
    if isinstance(exam_round, int):
        if not 1 <= exam_round <= 9:
            raise ValueError('invalid exam round')
        round_label = f'{exam_round}회'
        seed = (f'cbt-v38-reviewed-{year}' if exam_round == legacy_round
                else f'cbt-v38-reviewed-{year}-round-{exam_round}')
    else:
        round_text = str(exam_round).strip()
        if not round_text:
            raise ValueError('invalid exam round')
        round_label = round_text
        seed = f"cbt-v38-reviewed-{year}-round-{round_text.replace(' ', '-')}"
    bank_id = str(uuid.uuid5(uuid.NAMESPACE_URL, seed))
    if version < 1:
        raise ValueError('version must be positive')
    bank = dict(format=1, id=bank_id, version=version, title=f'{year} reviewed sample',
                pdfId='jpg-reviewed-v38', questions=[], hashes={})
    payload, seen = {}, set()
    for decision in decisions:
        if not decision['exam'].startswith(str(year)) or decision['status'] != 'REVIEWED_PASS':
            continue
        if isinstance(exam_round, int):
            match = re.search(r'\bround\s+(\d+)\b', decision['exam'], re.IGNORECASE)
            if (match and int(match.group(1)) != exam_round) or (not match and exam_round != legacy_round):
                continue
        else:
            if f'round {round_label}'.lower() not in decision['exam'].lower():
                continue
        if decision['full_crop_validation'] != 'completed':
            raise ValueError('incomplete review')
        key = decision['page'], decision['number']
        if key in seen:
            raise ValueError('duplicate question')
        seen.add(key)
        q = index[key]
        audit = approve(source, q, decision)
        if (q['answer'] != decision['printed_answer'] and not audit) or len(q['answer_region']) != 1:
            raise ValueError('answer mismatch or ambiguous ownership')
        item_id = str(uuid.uuid5(uuid.UUID(bank_id), f'{key[0]}:{key[1]}'))
        refs, coords = {}, []
        for field, region_key in [('images', 'question_regions'), ('explanations', 'solution_regions')]:
            refs[field] = []
            regions = q[region_key]
            if not regions and not (field == 'explanations' and audit and not audit['requiredExplanation']):
                raise ValueError('missing reviewed fragment')
            for position, region in enumerate(regions):
                src = (resolve_source(source, region['source'])).resolve()
                if source not in src.parents:
                    raise ValueError('source path outside input')
                blob = src.read_bytes()
                with Image.open(io.BytesIO(blob)) as im:
                    box = region['box']
                    if not (len(box) == 4 and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
                        raise ValueError('invalid box')
                    pixels = [round(box[i] * (im.width if i % 2 == 0 else im.height)) for i in range(4)]
                    if pixels != region['originalPixelBox']:
                        raise ValueError('recorded pixel coordinates differ')
                    crop = im.crop(tuple(pixels))
                    image = io.BytesIO()
                    crop.save(image, format='PNG')
                    crop.close()
                name = f'images/{item_id}-{field}-{position}.png'
                payload[name] = image.getvalue()
                bank['hashes'][name] = digest(payload[name])
                refs[field].append(name)
                coords.append(dict(kind=field, order=position, sourceFile=region['source'],
                                   sourceSha256=digest(blob), page=region['page'], pixelBox=pixels))
        answer_page = q['answer_region'][0]['page']
        bank['questions'].append(dict(id=item_id, rev=1, number=q['number'], certificate='소방설비기사(전기)',
            year=year, round=round_label, subject=decision['subject'], page=q['page'],
            bookPage='', type='choice', options=[1, 2, 3, 4], text='', tags=[], status='ready', reasons=[],
            answer=dict(kind='single', ids=[decision['printed_answer']], page=answer_page),
            images=refs['images'], explanations=refs['explanations'],
            sourcePages=sorted({r['page'] for r in q['question_regions']}),
            explanationPages=sorted({r['page'] for r in q['solution_regions']}),
            provenance=dict(validationStatus='REVIEWED_PASS', automaticApproval=False,
                            reviewer='codex-source-comparison', areas=coords)))
        if audit:
            audit['imageHashes'] = {name:bank['hashes'][name] for names in refs.values() for name in names}
            audit['images'] = refs['images']
            audit['explanations'] = refs['explanations']
            bank['questions'][-1]['sourceReviewAudit'] = audit
            bank['questions'][-1]['provenance']['reviewPolicy'] = 'source-bound-v1'
    if not seen:
        raise ValueError('no reviewed questions')
    data = json.dumps(bank, ensure_ascii=False, separators=(',', ':')).encode('utf8')
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('xb') as stream, zipfile.ZipFile(stream, 'w', zipfile.ZIP_STORED) as archive:
        for name, blob in payload.items():
            archive.writestr(name, blob)
        archive.writestr('bank.json', data)
        archive.writestr('bank.sha256', digest(data))
    with zipfile.ZipFile(output) as archive:
        if archive.testzip():
            raise ValueError('corrupt ZIP')
    return {'questions': len(seen), 'multiExplanation': sum(len(q['explanations']) > 1 for q in bank['questions']),
            'sha256': digest(output.read_bytes())}


def main():
    parser = argparse.ArgumentParser()
    for name in ('source', 'ownership', 'review', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--year', required=True, type=int, choices=range(2019, 2026))
    parser.add_argument('--version', type=int, default=1)
    parser.add_argument('--round', type=int, dest='exam_round')
    args = parser.parse_args()
    print(json.dumps(export(args.source, args.ownership, args.review, args.output, args.year, args.version, args.exam_round)))


if __name__ == '__main__':
    main()
