"""Analyze ordered, single-column practical scans into pixel-coordinate candidates.

Run with python -m v3.practical.analyze_sitting --help. Explicitly supply pages
in reading order and adjust the content band to exclude running headers/footers.
Visual evidence is heuristic. In particular, a points marker is a location
candidate and pill labels are inferred from their color and shape.
"""
import argparse
import io
import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from v3.export_reviewed_regions import digest


@dataclass(frozen=True)
class Mark:
    kind: str
    box: tuple
    number: int | None = None


def _runs(mask):
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    return zip(edges[::2], edges[1::2])


def _glyph(mask):
    y, x = np.nonzero(mask)
    cropped = mask[y.min():y.max() + 1, x.min():x.max() + 1]
    return cv2.resize(cropped.astype('float32'), (16, 24), interpolation=cv2.INTER_AREA)


def digit_templates(font_paths=()):
    """Build glyph references from PIL's default font and optional local fonts."""
    fonts = [ImageFont.load_default(size=56)]
    if not font_paths:
        font_paths = [p for p in (Path('C:/Windows/Fonts/malgunbd.ttf'), Path('C:/Windows/Fonts/arialbd.ttf'))
                      if p.exists()]
    fonts.extend(ImageFont.truetype(str(path), 56) for path in font_paths)
    templates = []
    for font in fonts:
        for digit in range(10):
            canvas = Image.new('L', (100, 100))
            ImageDraw.Draw(canvas).text((5, 5), str(digit), fill=255, font=font)
            templates.append((digit, _glyph(np.asarray(canvas) > 120)))
    return templates


def _components(mask):
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype('uint8'))
    return [tuple(map(int, row)) for row in stats[1:]]


def _numbers(purple, templates):
    components = sorted(_components(purple[:, :185]), key=lambda box: box[0])
    glyphs = [(x, y, w, h) for x, y, w, h, area in components
              if 3 <= w <= 32 and 9 <= h <= 48 and area >= 12]
    for x, y, w, h in glyphs:
        neighbors = [(a, b, c, d) for a, b, c, d in glyphs
                     if -1 <= a - x - w <= max(5, h * .42)
                     and abs(y - b) <= h * .22 and abs(d - h) <= h * .25]
        if len(neighbors) != 1:
            continue
        a, b, c, d = neighbors[0]
        digits = []
        for left, top, width, height in ((x, y, w, h), (a, b, c, d)):
            glyph = _glyph(purple[top:top + height, left:left + width])
            error, digit = min((float(np.abs(glyph - ref).mean()), value)
                               for value, ref in templates)
            if error > .30:
                break
            digits.append(digit)
        if len(digits) == 2 and 1 <= (number := 10 * digits[0] + digits[1]) <= 20:
            yield Mark('number', (x, min(y, b), a + c, max(y + h, b + d)), number)


def _dividers(purple):
    for top, bottom in _runs(purple.sum(axis=1) >= 30):
        if bottom - top > 10:
            continue
        spans = list(_runs(purple[top:bottom].any(axis=0)))
        if len(spans) >= 10 and spans[-1][1] - spans[0][0] >= 440:
            yield Mark('divider', (spans[0][0], top, spans[-1][1], bottom))


def _pills(mask, gray, kind):
    for x, y, w, h, area in _components(mask[:, :300]):
        if x > 190 or not (25 <= w <= 180 and 9 <= h <= 46 and 1.8 <= w / h <= 9):
            continue
        interior = gray[y + h//4:y + 3*h//4, x + w//8:x + 7*w//8]
        fill = area / (w * h)
        solid = fill >= .45 and (interior > 190).mean() >= .012
        outlined = (.12 <= fill < .45 and (interior > 190).mean() >= .35 and
                    mask[y:y + 3, x + w//4:x + 3*w//4].mean() >= .5 and
                    mask[y + h - 3:y + h, x + w//4:x + 3*w//4].mean() >= .5 and
                    mask[y + h//4:y + 3*h//4, x:x + 3].any() and
                    mask[y + h//4:y + 3*h//4, x + w - 3:x + w].any())
        if solid or outlined:
            yield Mark(kind, (x, y, x + w, y + h))


def detect_marks(image, templates=None):
    """Return candidate markers in original, half-open pixel coordinates."""
    if templates is None:
        templates = digit_templates()
    height = round(image.height * 1000 / image.width)
    rgb = np.asarray(image.convert('RGB').resize((1000, height), Image.Resampling.BILINEAR))
    r, g, b = rgb.astype('int16').transpose(2, 0, 1)
    purple = (b - g >= 16) & (r - g >= 9) & (g < 205)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    black = (gray < 100) & (np.maximum(r, b) - g < 25)
    marks = [*_numbers(purple, templates), *_dividers(purple),
             *_pills(purple, gray, 'answer'), *_pills(black, gray, 'explanation')]
    for mark in list(marks):
        if mark.kind != 'number':
            continue
        _, y, _, bottom = mark.box
        top = max(0, y - 5)
        band = (gray[top:bottom + 5, 760:] < 150)
        # A compact group at the right margin is consistent with a points label.
        groups = list(_runs(band.any(axis=0)))
        if 3 <= len(groups) <= 14 and 12 <= groups[-1][1] - groups[0][0] <= 100:
            marks.append(Mark('points', (760 + groups[0][0], top,
                                         760 + groups[-1][1], min(height, bottom + 5))))
    scales = (image.width / 1000, image.height / height)
    return sorted((Mark(mark.kind, tuple(round(v * scales[i % 2])
                                         for i, v in enumerate(mark.box)), mark.number)
                   for mark in marks), key=lambda mark: (mark.box[1], mark.box[0]))


def _regions(pages, start, end):
    regions = []
    for index in range(start[0], end[0] + 1):
        page = pages[index]
        left, top, right, bottom = page['contentBox']
        if index == start[0]:
            top = start[1]
        if index == end[0]:
            bottom = end[1]
        if top < bottom:
            regions.append(dict(page=page['page'], source=page['source'],
                                box=[left, top, right, bottom]))
    return regions


def _question(pages, marks, start, end):
    index, number = start
    top = (index, number.box[1])
    section = [(i, mark) for i in range(index, end[0] + 1) for mark in marks[i]
               if top <= (i, mark.box[1]) < end]
    quality, continuation = [], []
    evidence = {}
    for kind in ('points', 'divider', 'answer', 'explanation'):
        hits = [(i, mark) for i, mark in section if mark.kind == kind]
        if kind == 'points':
            hits = [(index, m) for m in marks[index] if m.kind == kind
                    and m.box[1] <= number.box[1] < m.box[3]]
        if len(hits) != 1:
            quality.append(dict(code=f'{"missing" if not hits else "ambiguous"}-{kind}'))
        if hits:
            i, mark = hits[0]
            evidence[kind] = dict(page=pages[i]['page'], box=list(mark.box))
    # Never include an answer/explanation pill in the proposed prompt crop.
    splits = [(i, m.box[1], m.box[3] if m.kind == 'divider' else m.box[1])
              for i, m in section if m.kind in ('divider', 'answer', 'explanation')]
    split = min(splits, default=None)
    prompt_end = split[:2] if split else end
    solution_start = (split[0], split[2]) if split else end
    if split and any(
            i == split[0] and split[1] <= m.box[1] < split[2]
            for i, m in section if m.kind in ('answer', 'explanation')):
        quality.append(dict(code='overlapping-split-markers'))
        solution_start = prompt_end
    order = [(evidence[k]['page'], evidence[k]['box'][1])
             for k in ('divider', 'answer', 'explanation') if k in evidence]
    if order != sorted(order):
        quality.append(dict(code='marker-order'))
    images = _regions(pages, top, prompt_end)
    explanations = _regions(pages, solution_start, end)
    if len(images) > 1:
        continuation.append(dict(code='prompt-continues'))
    if len(explanations) > 1:
        continuation.append(dict(code='explanation-continues'))
    first_page = pages[index]['page']
    last_page = (explanations or images or [dict(page=first_page)])[-1]['page']
    return dict(number=number.number, page=first_page, pageRange=[first_page, last_page],
                questionType=None, numberBox=list(number.box), markers=evidence,
                images=images, explanations=explanations,
                answerPage=evidence.get('answer', {}).get('page'),
                qualityWarnings=quality, continuationWarnings=continuation, artifactWarnings=[])


def analyze_sitting(paths, *, first_page=1, expected_count=20, content_band=(0, .04, 1, .96),
                    font_paths=()):
    """Return a JSON-ready manifest. Page numbers follow the given input order."""
    paths = list(map(Path, paths))
    if not paths or len({p.name for p in paths}) != len(paths):
        raise ValueError('provide ordered pages with unique file names')
    if not (first_page >= 1 and 1 <= expected_count <= 20):
        raise ValueError('invalid first page or expected count')
    l, t, r, b = content_band
    if not (0 <= l < r <= 1 and 0 <= t < b <= 1):
        raise ValueError('invalid normalized content band')
    pages, marks = [], []
    templates = digit_templates(font_paths)
    for index, path in enumerate(paths):
        blob = path.read_bytes()
        with Image.open(io.BytesIO(blob)) as image:
            left, top, right, bottom = box = [round(v * image.size[i % 2])
                                               for i, v in enumerate(content_band)]
            pages.append(dict(page=first_page + index, source=path.name, sha256=digest(blob),
                              size=list(image.size), contentBox=box))
            page_marks = detect_marks(image, templates)
        marks.append([m for m in page_marks if left <= m.box[0] < right
                      and top <= m.box[1] < bottom])
    starts = [(i, m) for i, page in enumerate(marks) for m in page if m.kind == 'number']
    ends = [(i, m.box[1]) for i, m in starts[1:]] + [(len(pages) - 1, pages[-1]['contentBox'][3])]
    questions = [_question(pages, marks, start, end) for start, end in zip(starts, ends)]
    warnings = []
    if [q['number'] for q in questions] != list(range(1, expected_count + 1)):
        warnings.append(dict(code='question-number-sequence'))
    # Leading solution evidence can belong to an undetected question or to
    # the preceding sitting. It has no candidate owner to carry a warning.
    first_start = (starts[0][0], starts[0][1].box[1]) if starts else (len(pages), 0)
    if any((i, m.box[1]) < first_start and m.kind in ('divider', 'answer', 'explanation')
           for i, page in enumerate(marks) for m in page):
        warnings.append(dict(code='unassigned-solution-markers'))
    if questions:
        questions[-1]['continuationWarnings'].append(dict(code='end-of-input-boundary'))
    return dict(schema=1, automaticApproval=False, expectedCount=expected_count,
                pages=pages, questions=questions, warnings=warnings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('pages', nargs='+', type=Path)
    parser.add_argument('--first-page', default=1, type=int)
    parser.add_argument('--expected-count', default=20, type=int)
    parser.add_argument('--font', action='append', default=[])
    parser.add_argument('--content-band', nargs=4, type=float, default=(0, .04, 1, .96))
    args = parser.parse_args()
    manifest = analyze_sitting(args.pages, first_page=args.first_page, expected_count=args.expected_count,
                               content_band=args.content_band, font_paths=args.font)
    with args.output.open('x', encoding='utf8') as stream:
        json.dump(manifest, stream, ensure_ascii=False, indent=2)


if __name__ == '__main__':
    main()
