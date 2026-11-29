"""Propose removal of visibly detached page footers from solution fragments."""
from v3.source_files import resolve_source
import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from v3.recover_questions import trim_detached_footer
from v3.visual import read_image


def trim_detached_top_speck(image, box):
    """Discard a tiny clipped header remnant separated from body ink by whitespace."""
    h, w = image.shape[:2]
    x0, y0, x1, y1 = box
    top, bottom = round(y0*h), min(round(y1*h), round((y0+.06)*h))
    gray = cv2.cvtColor(image[top:bottom, round(x0*w):round(x1*w)], cv2.COLOR_BGR2GRAY)
    rows = (gray < 175).sum(axis=1)
    occupied = np.flatnonzero(rows)
    if not len(occupied) or occupied[0] > 1:
        return box
    gaps = np.flatnonzero(np.diff(occupied) >= .012*h)
    if not len(gaps):
        return box
    first_gap = int(gaps[0])
    end_speck, next_ink = int(occupied[first_gap]), int(occupied[first_gap+1])
    if rows[:end_speck+1].sum() > .00004*h*w or next_ink-end_speck < .012*h:
        return box
    new_top = max(y0, (top+next_ink-round(.003*h))/h)
    return [x0, new_top, x1, y1] if new_top < y1 else box


def trim_exam_opening_header(image, box, number_top, *, pale_banner=False):
    """Propose removal of a detached full-width exam header before body ink."""
    h, w = image.shape[:2]
    x0, y0, x1, y1 = box
    if y0 > .10 or number_top <= .20:
        return box
    top, end = round(y0*h), min(round(number_top*h), round(y1*h))
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    # Evidence of a printed full-page heading, not just a line or table in a
    # single column; both text and diagrams in the body are otherwise kept.
    band = gray[top:end]
    dark_header = np.any((band < 175).sum(axis=1) > .65*w)
    broad_pale_rows = ((band < 220).sum(axis=1) > .70*w) & ((band >= 175).sum(axis=1) > .30*w)
    pale_header = pale_banner and np.count_nonzero(broad_pale_rows) >= .012*h
    if not (dark_header or pale_header):
        return box
    left, right = round(x0*w), round(x1*w)
    active = (gray[top:end, left:right] < 175).sum(axis=1) >= 4
    if pale_header:
        active |= broad_pale_rows
    gaps=[]
    start=None
    for i, value in enumerate(active):
        if not value and start is None:
            start=i
        elif value and start is not None:
            if i-start >= .02*h:
                gaps.append((start,i))
            start=None
    if not gaps:
        return box
    gap = max(gaps, key=lambda item: item[1]-item[0])
    new_top = max(y0, (top+gap[1]-round(.003*h))/h)
    return [x0,new_top,x1,y1] if new_top < y1 else box


def trim(source, ownership, output):
    source, output = source.resolve(), output.resolve()
    if output.exists() or source == output or source in output.parents:
        raise ValueError('output exists or inside source')
    data = json.loads(ownership.read_text(encoding='utf8'))
    output.mkdir(parents=True)
    (output / 'review-crops').mkdir()
    cache, changed = {}, []
    opening_tops = {q['page']: q['validation_evidence']['numberBox'][1]
                    for q in data['questions'] if q['number'] == 1 and q['col'] == 0
                    and q.get('validation_evidence', {}).get('numberBox')}
    for q in data['questions']:
        for index, area in enumerate(q['solution_regions']):
            # Never remove an end containing an answer; answers anchor ownership.
            has_answer = any(a['page'] == area['page'] and a['source'] == area['source']
                   and a['box'][0] < area['box'][2] and a['box'][2] > area['box'][0]
                   and a['box'][1] < area['box'][3] and a['box'][3] > area['box'][1]
                   for a in q['answer_region'])
            path = (resolve_source(source, area['source'])).resolve()
            if source not in path.parents:
                raise ValueError('source path escapes input')
            if path not in cache:
                cache[path] = read_image(path)
            box = area['box'] if has_answer else trim_detached_footer(cache[path], area['box'])
            box = trim_detached_top_speck(cache[path], box)
            if (q['col'] == 0 and area['page'] == q['page'] and area['page'] in opening_tops
                    and area['box'][0] >= .4 and area['box'][1] <= .10):
                box = trim_exam_opening_header(cache[path], box, opening_tops[area['page']])
            if has_answer and any(a['page'] == area['page'] and a['source'] == area['source']
                                  and a['box'][0] < box[2] and a['box'][2] > box[0]
                                  and a['box'][1] < box[1]
                                  for a in q['answer_region']):
                box = area['box']
            if box == area['box']:
                continue
            area['box'] = box
            area['evidence'] += '; detached-footer-candidate'
            with Image.open(path) as im:
                w, h = im.size
                pixels = [round(box[i] * (w if i % 2 == 0 else h)) for i in range(4)]
                name = f"p{q['page']:05}-c{q['col']}-q{q['number']:02}-solution-{index}.png"
                im.crop(tuple(pixels)).save(output / 'review-crops' / name)
            area.update(originalPixelBox=pixels, reviewCrop='review-crops/' + name)
            q['issues'].append('trimmed-solution-boundary-unverified')
            q['validation_status'] = 'REVIEW'
            changed.append([q['page'], q['number'], index])
    data['solutionTrim'] = {'changed': changed, 'status': 'REVIEW'}
    (output / 'ownership.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')
    return data['solutionTrim']


def main():
    p = argparse.ArgumentParser()
    for name in ('source', 'ownership', 'output'):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    print(json.dumps(trim(a.source, a.ownership, a.output)))


if __name__ == '__main__':
    main()
