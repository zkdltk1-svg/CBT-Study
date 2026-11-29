"""Resumable, page-by-page visual candidate survey for the local textbook.

Page records are independent checkpoints. They are not approved questions,
exam metadata, or complete cross-page ownership graphs.
"""
import argparse
import hashlib
import json
import os
import time
from pathlib import Path

from PIL import Image
from v3.source_files import image_files, refresh_sources
from v3.survey import natural
from v3.visual import (read_image, load_templates, detect_numbers, retry_gaps,
                       detect_regions, sequence_findings)


def run(source, templates, markers, output, start=1, count=None):
    source, output = source.resolve(), output.resolve()
    refresh_sources()
    if source == output or source in output.parents:
        raise ValueError('output must be outside the source')
    files = image_files(source)
    if start < 1 or start > len(files) or count is not None and count < 1:
        raise ValueError('invalid page range')
    output.mkdir(parents=True, exist_ok=True)
    pages = output/'pages'
    pages.mkdir(exist_ok=True)
    # Config fingerprint prevents accidental reuse after template/code changes.
    root = Path(__file__).resolve().parent
    config_parts = [root/'visual.py', root/'survey.py', root/'source_files.py', Path(__file__).resolve()]
    config_parts += sorted(p for d in (templates, markers) for p in d.glob('*.png'))
    signature = hashlib.sha256()
    signature.update(json.dumps([p.relative_to(source).as_posix() for p in files]).encode('utf8'))
    for path in config_parts:
        signature.update(path.name.encode('utf8'))
        signature.update(hashlib.sha256(path.read_bytes()).digest())
    fingerprint = signature.hexdigest()
    meta = {'format': 1, 'sourceFileCount': len(files), 'fingerprint': fingerprint,
            'scope': 'unverified visual candidates; no LLM and no automatic approval'}
    metafile = output/'scan.json'
    if metafile.exists():
        existing = json.loads(metafile.read_text(encoding='utf8'))
        if existing != meta:
            raise ValueError('scan configuration or source count changed; use a new output')
    else:
        metafile.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf8')
    detector = load_templates(templates)
    end = min(len(files), start-1+count) if count else len(files)
    started = time.perf_counter()
    created = skipped = 0
    for index in range(start-1, end):
        path = files[index]
        dest = pages/f'{index+1:05d}.json'
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if dest.exists():
            saved = json.loads(dest.read_text(encoding='utf8'))
            if saved['source'] != path.relative_to(source).as_posix() or saved['sourceSha256'] != digest:
                raise ValueError(f'source changed at page {index+1}')
            skipped += 1
            continue
        image = read_image(path)
        numbers = retry_gaps(image, detector, detect_numbers(image, detector))
        regions = detect_regions(image, numbers, markers)
        with Image.open(path) as original:
            size = list(original.size)
        record = {'index': index+1, 'source': path.relative_to(source).as_posix(), 'sourceSha256': digest,
                  'sourceSize': size, 'exam': None, 'date': None, 'subject': None,
                  'status': 'REVIEW', 'numbers': numbers, 'regions': regions,
                  'sequenceFindings': sequence_findings(numbers),
                  'limitations': ['exam and subject unverified', 'cross-page ownership unverified',
                                  'no learning-bank approval']}
        tmp = dest.with_suffix('.tmp')
        tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding='utf8')
        os.replace(tmp, dest)
        created += 1
        if created % 10 == 0 or index+1 == end:
            print(f'page {index+1}/{len(files)}; created={created}; reused={skipped}; '
                  f'elapsed={time.perf_counter()-started:.1f}s', flush=True)
    return {'created': created, 'reused': skipped, 'end': end, 'total': len(files),
            'elapsedSeconds': round(time.perf_counter()-started, 2)}


def main():
    parser = argparse.ArgumentParser()
    for name in ('source', 'templates', 'markers', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--start', type=int, default=1)
    parser.add_argument('--count', type=int)
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.templates, args.markers, args.output,
                         args.start, args.count)))


if __name__ == '__main__':
    main()
