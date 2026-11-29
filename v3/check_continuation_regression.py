"""Compare candidate crops with frozen source-reviewed development references."""
from v3.source_files import resolve_source
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image


def pixels(box, size):
    w, h = size
    return [round(v * (w if i % 2 == 0 else h)) for i, v in enumerate(box)]


def compare(case, regions, source):
    errors = []
    expected = case['expected']
    if [(a['page'], a['source']) for a in regions] != [(a['page'], a['source']) for a in expected]:
        errors.append('fragment-count-or-source-order')
    if len(regions) == len(expected):
        for i, (ref, actual) in enumerate(zip(expected, regions)):
            if ref['source'] != actual['source']:
                continue
            with Image.open(resolve_source(source, ref['source'])) as im:
                gray = np.asarray(im.convert('L'))
                x0, y0, x1, y1 = pixels(ref['box'], im.size)
                ax0, ay0, ax1, ay1 = pixels(actual['box'], im.size)
                ink = gray[y0:y1, x0:x1] < 175
                covered = np.zeros(ink.shape, dtype=bool)
                # Two original pixels allow rounding at a reviewed boundary.
                l, t = max(x0, ax0-2), max(y0, ay0-2)
                r, b = min(x1, ax1+2), min(y1, ay1+2)
                if l < r and t < b:
                    covered[t-y0:b-y0, l-x0:r-x0] = True
                missing = int((ink & ~covered).sum())
                if missing > max(4, int(ink.sum() * .001)):
                    errors.append(f'fragment-{i}-missing-source-ink:{missing}')
    for forbidden in case.get('forbidden', []):
        for area in regions:
            if area['page'] != forbidden['page']:
                continue
            a, b = area['box'], forbidden['box']
            intersection = [max(a[0],b[0]),max(a[1],b[1]),min(a[2],b[2]),min(a[3],b[3])]
            if intersection[0] >= intersection[2] or intersection[1] >= intersection[3]:
                continue
            with Image.open(resolve_source(source, area['source'])) as im:
                ink = np.asarray(im.crop(pixels(intersection, im.size)).convert('L')) < 175
                if int(ink.sum()) > 4:
                    errors.append(f'foreign-content-at-page-{area["page"]}')
    return errors


def run(truth_path, batch):
    truth = json.loads(truth_path.read_text(encoding='utf8'))
    source = Path(truth['sourceDirectory'])
    for filename, expected in truth['sourceSha256'].items():
        path = resolve_source(source, filename)
        if not path.is_file():
            raise FileNotFoundError(path)
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f'source hash changed: {filename}')
    results = []
    for case in truth['cases']:
        base = batch / case['folder']
        path = base/'quality/ownership.json'
        if not path.exists():
            path = base/'overlap/ownership.json'
        data = json.loads(path.read_text(encoding='utf8'))
        q = next(q for q in data['questions'] if (q['page'], q['number']) == (case['page'], case['number']))
        errors = compare(case, q['solution_regions'], source)
        if q['answer'] != case['answer']:
            errors.append('answer-changed')
        manifest = json.loads((base/'candidate-bank/manifest.json').read_text(encoding='utf8'))
        entry = next(e for e in manifest['questions'] if (e['sourcePage'],e['number']) == (case['page'],case['number']))
        exports = entry['solutionImages']
        if len(exports) != len(q['solution_regions']):
            errors.append('export-fragment-count')
        for order, (export, area) in enumerate(zip(exports, q['solution_regions'])):
            path = base/'candidate-bank'/export['path']
            with Image.open(resolve_source(source, area['source'])) as original, Image.open(path) as crop:
                box = pixels(area['box'], original.size)
                if (export['order'] != order or export['pixelBox'] != box
                        or export['source'] != area['source']
                        or export['sourceSha256'] != truth['sourceSha256'][area['source']]
                        or hashlib.sha256(path.read_bytes()).hexdigest() != export['sha256']
                        or not np.array_equal(np.asarray(crop), np.asarray(original.crop(box)))):
                    errors.append(f'export-{order}-pixel-or-provenance-mismatch')
        results.append(dict(id=case['id'],category=case['category'],fragments=len(q['solution_regions']),
                            errors=errors,passed=not errors))
    return dict(scope=truth['scope'],passed=sum(r['passed'] for r in results),total=len(results),results=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('truth', type=Path)
    parser.add_argument('batch', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = run(args.truth, args.batch)
    if args.output:
        with args.output.open('x', encoding='utf8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False))
    raise SystemExit(0 if result['passed'] == result['total'] else 1)


if __name__ == '__main__':
    main()
