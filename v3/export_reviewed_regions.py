"""Export source-reviewed ownership fragments in their recorded reading order."""
from v3.release_checks import (ReviewSources, confirm_metadata, publish, check_exam, checked_pixels, check_order,
                               check_overlap, content, indexed, integer, item_key, printed,
                               reviewer, round_key, same_exam, subject_name)
import argparse
import hashlib
import io
import json
import uuid
from pathlib import Path

from v3.review_binding import approve


def digest(data):
    return hashlib.sha256(data).hexdigest()


def export(source, ownership, review, output, year, version=1, exam_round=None):
    source, output = source.resolve(), output.resolve()
    if output.exists() or source == output or source in output.parents:
        raise ValueError('output exists or is inside source')
    records = json.loads(ownership.read_text(encoding='utf8'))['questions']
    decisions = json.loads(review.read_text(encoding='utf8'))['items']
    index = indexed(records)
    originals = ReviewSources(source)
    legacy_round = 1 if year == 2021 else 4
    exam_round = legacy_round if exam_round is None else exam_round
    season = check_exam(year, exam_round)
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
    if type(version) is not int or version < 1:
        raise ValueError('version must be positive')
    bank = dict(format=1, id=bank_id, version=version, title=f'{year} reviewed sample',
                pdfId='jpg-reviewed-v38', questions=[], hashes={})
    payload, seen = {}, set()
    for decision in decisions:
        if (decision.get('status') != 'REVIEWED_PASS'
                or not same_exam(decision.get('exam'), year, exam_round, legacy_round)):
            continue
        if decision.get('full_crop_validation') != 'completed':
            raise ValueError('incomplete review')
        key = item_key(decision)
        if key in seen or any(n == key[1] for _, n in seen):
            raise ValueError('duplicate question')
        seen.add(key)
        if key not in index:
            raise ValueError('candidate missing')
        q = index[key]
        subject = subject_name(decision.get('subject'))
        printed(decision.get('printed_answer'))
        for row in (q, decision):
            confirm_metadata(row, year, season, subject)
        originals.begin()
        metadata = dict(year=year, round=season, subject=subject)
        audit = approve(source, q, decision, sources=originals, metadata=metadata)
        if (q['answer'] != decision['printed_answer'] and not audit) or len(q['answer_region']) != 1:
            raise ValueError('answer mismatch or ambiguous ownership')
        item_id = str(uuid.uuid5(uuid.UUID(bank_id), f'{key[0]}:{key[1]}'))
        answer = q['answer_region'][0]
        answer_page = integer(answer.get('page'), label='answer page')
        source_name = answer['source']
        with originals.image(source_name, answer.get('sourceSha256'),
                             decision.get('sourceHashes', {}).get(source_name),
                             q.get('sourceHashes', {}).get(source_name)) as image:
            if 'box' in answer or 'originalPixelBox' in answer:
                checked_pixels(answer, image.size)
        if q['question_regions'][0]['page'] != key[0]:
            raise ValueError('question page mismatch')
        if answer.get('value', q['answer']) != q['answer'] and not (audit and audit.get('answerCorrection')):
            raise ValueError('answer ownership mismatch')
        if not audit:
            printed(q.get('answer'))
        refs, coords = {}, []
        rectangles = dict(images=[], explanations=[])
        for field, region_key in [('images', 'question_regions'), ('explanations', 'solution_regions')]:
            refs[field] = []
            regions = q[region_key]
            if not regions and not (field == 'explanations' and audit and not audit['requiredExplanation']):
                raise ValueError('missing reviewed fragment')
            last_page = 0
            for position, region in enumerate(regions):
                last_page = check_order(region, position, last_page)
                name = region['source']
                with originals.image(name, region.get('sourceSha256'),
                                     decision.get('sourceHashes', {}).get(name),
                                     (audit or q).get('sourceHashes', {}).get(name)) as im:
                    if 'originalPixelBox' not in region:
                        raise ValueError('recorded pixel coordinates missing')
                    pixels = checked_pixels(region, im.size)
                    rectangles[field].append((name, pixels))
                    with im.crop(tuple(pixels)) as crop:
                        content(crop)
                        image = io.BytesIO()
                        crop.save(image, format='PNG')
                name = f'images/{item_id}-{field}-{position}.png'
                payload[name] = image.getvalue()
                bank['hashes'][name] = digest(payload[name])
                refs[field].append(name)
                coords.append(dict(kind=field, order=position, sourceFile=region['source'],
                                   sourceSha256=originals.hashes[region['source']], page=region['page'], pixelBox=pixels))
        check_overlap(rectangles)
        if q['solution_regions'] and not any(r['page'] == answer_page and r['source'] == answer['source']
                                            for r in q['solution_regions']):
            raise ValueError('answer is not on an explanation page')
        bank['questions'].append(dict(id=item_id, rev=1, number=q['number'], certificate='소방설비기사(전기)',
            year=year, round=round_label, subject=subject, page=q['page'],
            bookPage='', type='choice', options=[1, 2, 3, 4], text='', tags=[], status='ready', reasons=[],
            answer=dict(kind='single', ids=[decision['printed_answer']], page=answer_page),
            images=refs['images'], explanations=refs['explanations'],
            sourcePages=sorted({r['page'] for r in q['question_regions']}),
            explanationPages=sorted({r['page'] for r in q['solution_regions']}),
            provenance=dict(validationStatus='REVIEWED_PASS', automaticApproval=False,
                            reviewer=reviewer(decision), areas=coords)))
        if audit:
            audit['imageHashes'] = {name:bank['hashes'][name] for names in refs.values() for name in names}
            audit['images'] = refs['images']
            audit['explanations'] = refs['explanations']
            bank['questions'][-1]['sourceReviewAudit'] = audit
            bank['questions'][-1]['provenance']['reviewPolicy'] = 'source-bound-v1'
    if not seen:
        raise ValueError('no reviewed questions')
    checksum = publish(output, originals, bank, payload)
    return {'questions': len(seen), 'multiExplanation': sum(len(q['explanations']) > 1 for q in bank['questions']),
            'sha256': checksum}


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
