"""Refine ambiguous printed answer candidates using the glyph interior.

All results remain review candidates; matching is not ownership verification.
"""
from v3.source_files import resolve_source
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from v3.visual import read_gray, read_image


def classify(image, answer, templates):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    x, y, right, bottom = [round(v * (w if i % 2 == 0 else h))
                            for i, v in enumerate(answer['box'])]
    roi = gray[max(0, y-4):min(h, bottom+5), right:min(w, right+35)]
    if roi.shape[0] < 18 or roi.shape[1] < 18:
        return None
    matches = []
    for template in templates:
        if template.shape != (18, 18):
            return None
        _, score, _, location = cv2.minMaxLoc(cv2.matchTemplate(roi, template, cv2.TM_CCOEFF_NORMED))
        matches.append((score, location))
    _, (left, top) = max(matches)
    patch = roi[top:top+18, left:left+18][4:14, 4:14].astype(float)
    scores = []
    for template in templates:
        interior = template[4:14, 4:14].astype(float)
        if patch.std() == 0 or interior.std() == 0:
            return None
        scores.append(float(np.corrcoef(patch.ravel(), interior.ravel())[0, 1]))
    order = sorted(range(4), key=lambda i: scores[i], reverse=True)
    votes = []
    for threshold in (160, 0):
        mode = cv2.THRESH_BINARY if threshold else cv2.THRESH_BINARY + cv2.THRESH_OTSU
        binary = cv2.threshold(patch.astype(np.uint8), threshold, 255, mode)[1].astype(float)
        binary_scores = []
        for template in templates:
            other = cv2.threshold(template[4:14, 4:14], threshold, 255, mode)[1].astype(float)
            if binary.std() == 0 or other.std() == 0:
                return None
            binary_scores.append(float(np.corrcoef(binary.ravel(), other.ravel())[0, 1]))
        ranking = sorted(range(4), key=lambda i: binary_scores[i], reverse=True)
        votes.append({'method': 'fixed-160' if threshold else 'otsu', 'value': ranking[0]+1,
                      'score': binary_scores[ranking[0]],
                      'margin': binary_scores[ranking[0]]-binary_scores[ranking[1]]})
    return {'value': order[0]+1, 'score': scores[order[0]],
            'margin': scores[order[0]]-scores[order[1]], 'scores': scores, 'binaryVotes': votes}


def refine(source, markers, ownership, output):
    source, output = source.resolve(), output.resolve()
    if output.exists() or source == output or source in output.parents:
        raise ValueError('output exists or is inside source')
    data = json.loads(ownership.read_text(encoding='utf8'))
    templates = [read_gray(markers / f'answer-{i}.png') for i in range(1, 5)]
    cache, changed = {}, []
    for q in data['questions']:
        if len(q['answer_region']) != 1:
            continue
        a = q['answer_region'][0]
        if a.get('score') is None or a.get('margin') is None:
            continue
        if a['score'] >= .8 and a['margin'] >= .1:
            continue
        path = (resolve_source(source, a['source'])).resolve()
        if source not in path.parents:
            raise ValueError('source path escapes input')
        if path not in cache:
            cache[path] = read_image(path)
        result = classify(cache[path], a, templates)
        if not result:
            continue
        strong_gray = result['score'] >= .8 and result['margin'] >= .12
        consensus = (result['score'] >= .68 and result['margin'] >= .15
                     and all(v['value'] == result['value'] and v['score'] >= .55
                             and v['margin'] >= .1 for v in result['binaryVotes']))
        if not (strong_gray or consensus):
            continue
        old = a['value']
        if old == result['value']:
            continue
        a['value'] = result['value']
        a['interiorComparison'] = result
        a['previousValue'] = old
        q['answer'] = result['value']
        q['issues'].append('interior-glyph-candidate-requires-source-review')
        q['validation_status'] = 'REVIEW'
        changed.append([q['page'], q['number'], old, result['value']])
    data['glyphRefinement'] = {'changed': changed, 'status': 'REVIEW'}
    output.mkdir(parents=True)
    (output / 'ownership.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')
    return data['glyphRefinement']


def main():
    p = argparse.ArgumentParser()
    for name in ('source', 'markers', 'ownership', 'output'):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    print(json.dumps(refine(args.source, args.markers, args.ownership, args.output)))


if __name__ == '__main__':
    main()
