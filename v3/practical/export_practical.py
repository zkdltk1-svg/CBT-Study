"""Export a practical sitting after explicit source review of every question.

Review workflow: correct the manifest's candidates and set each questionType
to written or calculation after inspecting the source. The fingerprints
subcommand prints per-question fingerprints to copy into the review JSON.
The review JSON has an items array keyed by number. Each item needs status
REVIEWED_PASS, reviewer, fingerprint, reviewedAnswer "self", the three review
checks set true, and a resolutions array. Resolve each manifest/question
warning with its code, outcome "source-verified", and a source-based reason.
Generating fingerprints does not make a review decision.
"""
import argparse
import io
import json
import uuid
import zipfile
from pathlib import Path

from PIL import Image

from v3.export_reviewed_regions import digest


_WARNING_FIELDS = ('qualityWarnings', 'continuationWarnings', 'artifactWarnings')
_CHECKS = ('sourceCompared', 'boundariesChecked', 'answerOwnershipChecked')
_IMAGE_FIELDS = ('images', 'explanations')


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode('utf8')


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _int(value, minimum=1):
    return type(value) is int and value >= minimum


def _valid_box(box, size):
    return (isinstance(box, list) and len(box) == 4 and
            all(_int(v, 0) for v in box) and
            0 <= box[0] < box[2] <= size[0] and 0 <= box[1] < box[3] <= size[1])


def _load_sources(source, manifest):
    _require(manifest.get('schema') == 1 and manifest.get('automaticApproval') is False,
             'invalid candidate manifest')
    pages, blobs = {}, {}
    for page in manifest['pages']:
        name, number = page['source'], page['page']
        _require(isinstance(name, str) and name == Path(name).name and '\\' not in name
                 and ':' not in name and name not in ('', '.', '..') and name not in blobs,
                 'invalid or duplicate source file')
        _require(_int(number) and (not pages or number == next(reversed(pages)) + 1),
                 'source pages must be consecutive and ordered')
        path = (source / name).resolve()
        _require(path.parent == source, 'source file outside input')
        blob = path.read_bytes()
        _require(digest(blob) == page['sha256'], f'source hash mismatch: {name}')
        with Image.open(io.BytesIO(blob)) as image:
            _require(list(image.size) == page['size'] and _valid_box(page['contentBox'], image.size),
                     'invalid source dimensions or content box')
        pages[number], blobs[name] = page, blob
    _require(pages, 'no source pages')
    return pages, blobs


def _fingerprints(manifest):
    sitting = digest(_json_bytes(manifest))
    return {q['number']: digest(_json_bytes(dict(sitting=sitting, number=q['number'])))
            for q in manifest['questions']}


def review_fingerprints(source, manifest):
    """Derive review identifiers after checking the recorded source hashes."""
    _load_sources(Path(source).resolve(), manifest)
    return _fingerprints(manifest)


def _review(question, decision, fingerprint, sitting_warnings):
    _require(decision.get('status') == 'REVIEWED_PASS' and
             decision.get('fingerprint') == fingerprint and
             decision.get('reviewedAnswer') == 'self' and
             all(decision.get(key) is True for key in _CHECKS),
             'missing, incomplete, or stale source review')
    reviewer = decision.get('reviewer')
    _require(isinstance(reviewer, str) and reviewer.strip(), 'reviewer required')
    warning_lists = {field: list(question[field]) for field in _WARNING_FIELDS}
    warning_lists['qualityWarnings'].extend(sitting_warnings)
    codes = sorted({warning['code'] for entries in warning_lists.values() for warning in entries})
    resolutions = decision.get('resolutions', [])
    _require(isinstance(resolutions, list), 'invalid resolutions')
    for code in codes:
        matches = [r for r in resolutions if r.get('code') == code]
        _require(len(matches) == 1 and matches[0].get('outcome') == 'source-verified' and
                 isinstance(matches[0].get('reason'), str) and matches[0]['reason'].strip(),
                 f'unresolved audit warning: {code}')
    return dict(schema=1, automaticApproval=False, fingerprint=fingerprint,
                reviewFingerprint=decision['fingerprint'], reviewedAnswer='self',
                requiredExplanation=True, reviewer=reviewer, answerAudit=dict(acceptedValue='self'),
                warningCodes=codes, resolutions=resolutions, **warning_lists,
                **dict.fromkeys(_CHECKS, True))


def _render_regions(question, item_id, pages, blobs, payload):
    refs, areas = {}, []
    previous = None
    for field in _IMAGE_FIELDS:
        refs[field] = []
        _require(question[field], f'required {field} missing')
        for order, region in enumerate(question[field]):
            page = pages.get(region['page'])
            box, name = region['box'], region['source']
            _require(page and page['source'] == name and _valid_box(box, page['size']),
                     'invalid crop coordinates or source page')
            _require(previous is None or (page['page'], box[1]) >= previous,
                     'crop fragments overlap or are out of order')
            previous = (page['page'], box[3])
            with Image.open(io.BytesIO(blobs[name])) as image:
                crop = image.crop(box).convert('RGB')
                _require(crop.convert('L').getextrema()[0] < 220, 'blank reviewed fragment')
                png = io.BytesIO()
                crop.save(png, format='PNG')
            ref = f'images/{item_id}-{field}-{order}.png'
            payload[ref] = png.getvalue()
            refs[field].append(ref)
            areas.append(dict(kind=field, order=order, page=page['page'], sourceFile=name,
                              sourceSha256=page['sha256'], pixelBox=box))
    _require(question['pageRange'] == [areas[0]['page'], areas[-1]['page']] and
             question['page'] == areas[0]['page'], 'crop pages disagree with question range')
    _require(any(a['kind'] == 'explanations' and a['page'] == question['answerPage']
                 for a in areas), 'answer page must belong to the explanation')
    return refs, areas


def export_practical(source, manifest, review, output, *, year, exam_round, version=1):
    """Write a new ZIP and return its SHA-256 and question count.

    Source bytes are checked once and the exact checked bytes are used for all
    crops. The complete manifest is fingerprinted so changes to any geometry,
    source digest, warning, classification or sitting membership require review.
    """
    source, output = Path(source).resolve(), Path(output).resolve()
    _require(output != source and source not in output.parents and not output.exists(),
             'output exists or is inside source')
    _require(_int(year) and _int(exam_round) and _int(version), 'invalid bank metadata')
    pages, blobs = _load_sources(source, manifest)
    questions, decisions = manifest['questions'], review['items']
    numbers = [q['number'] for q in questions]
    _require(numbers and all(_int(n) and n <= 20 for n in numbers) and
             numbers == sorted(set(numbers)), 'missing, duplicate or unordered questions')
    items = {item['number']: item for item in decisions}
    _require(len(items) == len(decisions) and set(items) == set(numbers),
             'review must cover exactly the candidate questions')
    fingerprints = _fingerprints(manifest)
    bank_id = uuid.uuid5(uuid.NAMESPACE_URL, f'cbt-practical-fire-electric:{year}:{exam_round}')
    round_label = f'{exam_round}회'
    bank = dict(format=1, id=str(bank_id), version=version,
                title=f'{year}년 {round_label} 소방설비기사 실기(전기)', pdfId='jpg-practical-v44',
                questions=[], hashes={})
    payload = {}
    for q in questions:
        number, kind = q['number'], q['questionType']
        _require(kind in ('written', 'calculation'), 'reviewed practical question type required')
        audit = _review(q, items[number], fingerprints[number], manifest['warnings'])
        item_id = str(uuid.uuid5(bank_id, str(number)))
        refs, areas = _render_regions(q, item_id, pages, blobs, payload)
        image_hashes = {ref: digest(payload[ref]) for field in _IMAGE_FIELDS for ref in refs[field]}
        bank['hashes'].update(image_hashes)
        audit.update(**refs, imageHashes=image_hashes,
                     sourceHashes={area['sourceFile']: area['sourceSha256'] for area in areas})
        bank['questions'].append(dict(id=item_id, rev=1, number=number, year=year, round=round_label,
            certificate='소방설비기사(전기)', subject='실기', page=q['page'], bookPage='', type=kind,
            options=[], text='', tags=[], status='ready', reasons=[],
            answer=dict(kind='self', ids=[], page=q['answerPage']), **refs,
            provenance=dict(reviewPolicy='source-bound-v1', validationStatus='REVIEWED_PASS',
                            automaticApproval=False, reviewer=audit['reviewer'], areas=areas),
            sourceReviewAudit=audit))
    data = _json_bytes(bank)
    output.parent.mkdir(parents=True, exist_ok=True)
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, 'w', zipfile.ZIP_STORED) as archive:
        for name, blob in payload.items():
            archive.writestr(name, blob)
        archive.writestr('bank.json', data)
        archive.writestr('bank.sha256', digest(data))
    with zipfile.ZipFile(archive_buffer) as archive:
        _require(archive.testzip() is None, 'corrupt ZIP')
    blob = archive_buffer.getbuffer()
    with output.open('xb') as stream:
        try:
            stream.write(blob)
        except OSError:
            stream.close()
            output.unlink()
            raise
    return dict(questions=len(questions), sha256=digest(blob))


def _read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for command in ('fingerprints', 'export'):
        sub = commands.add_parser(command)
        sub.add_argument('source', type=Path)
        sub.add_argument('manifest', type=Path)
        if command == 'export':
            sub.add_argument('review', type=Path)
            sub.add_argument('output', type=Path)
            sub.add_argument('--year', required=True, type=int)
            sub.add_argument('--round', dest='exam_round', required=True, type=int)
            sub.add_argument('--version', type=int, default=1)
    args = parser.parse_args()
    manifest = _read_json(args.manifest)
    if args.command == 'fingerprints':
        result = review_fingerprints(args.source, manifest)
    else:
        result = export_practical(args.source, manifest, _read_json(args.review), args.output,
                                  year=args.year, exam_round=args.exam_round, version=args.version)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
