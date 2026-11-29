"""Propose leading explanation fragments for unresolved column/page transitions."""
from v3.source_files import resolve_source
import argparse
import json
from pathlib import Path

import cv2
from PIL import Image

from v3.continuations import leading_answer_candidates
from v3.continuation_gaps import GapAudit
from v3.ownership import fragment
from v3.survey import layout
from v3.trim_solutions import trim_detached_top_speck
from v3.visual import read_image, read_gray, template_hits
from v3.terminal_recovery import recover_terminal
from v3.answer_strokes import NativeStrokes


def recover(source, markers, visual, ownership, output):
    source, output = source.resolve(), output.resolve()
    if output.exists() or output == source or source in output.parents:
        raise ValueError('output exists or is inside source')
    pages = {p['index']: p for p in json.loads(visual.read_text(encoding='utf8'))['pages']}
    data = json.loads(ownership.read_text(encoding='utf8'))
    output.mkdir(parents=True)
    (output / 'review-crops').mkdir()
    cache, changed = {}, []
    audit = GapAudit(source, markers, pages, data['questions'])
    native=NativeStrokes(source,markers)
    diagnostics = []
    for q in data['questions']:
        if recover_terminal(audit,q,native):
            added = q['solution_regions'][-1]
            changed.append([q['page'], q['number'], added['page'], audit.slot(added) % 2])
            for index, area in enumerate(q['solution_regions'][-2:]):
                with Image.open(resolve_source(source, area['source'])) as im:
                    w, h = im.size
                    pixels = [round(v * (w if i % 2 == 0 else h))
                              for i, v in enumerate(area['box'])]
                    name = f"p{q['page']:05}-c{q['col']}-q{q['number']:02}-terminal-{index}.png"
                    im.crop(tuple(pixels)).save(output / 'review-crops' / name)
                area.update(originalPixelBox=pixels, reviewCrop='review-crops/' + name)
            q['issues'].append('recovered-solution-ownership-unverified')
            q['validation_status'] = 'REVIEW'
        areas, warnings = audit.propose(q)
        for warning in warnings:
            warning.update(ownerPage=q['page'], ownerColumn=q['col'], number=q['number'])
            diagnostics.append(warning)
        if warnings:
            q['issues'].append('continuation-gap-needs-review')
            q['continuationWarnings'] = warnings
            q['validation_status'] = 'REVIEW'
        for index, area in enumerate(areas):
            with Image.open(resolve_source(source, area['source'])) as im:
                w, h = im.size
                pixels = [round(v * (w if i % 2 == 0 else h))
                          for i, v in enumerate(area['box'])]
                name = f"p{q['page']:05}-c{q['col']}-q{q['number']:02}-gap-{index}.png"
                im.crop(tuple(pixels)).save(output / 'review-crops' / name)
            area.update(originalPixelBox=pixels, reviewCrop='review-crops/' + name)
            q['solution_regions'].append(area)
            changed.append([q['page'], q['number'], area['page'],
                            area['connectionEvidence']['column']])
        if areas:
            q['solution_regions'].sort(key=lambda a: (audit.slot(a), a['box'][1]))
            q['source_pages'] = sorted(set(q['source_pages']) | {a['page'] for a in areas})
            q['issues'].append('intermediate-column-ownership-unverified')
            q['validation_status'] = 'REVIEW'
        if q['answer_region'] or not q['question_regions']:
            continue
        needs_leading_marker = not q['solution_regions']
        if needs_leading_marker and q['question_regions'][-1]['box'][3] < .85:
            continue
        page, col = q['page'], q['col']
        if page not in pages:
            continue
        current = [r for r in pages[page]['regions'] if r['col'] == col]
        if not current or current[-1]['number'] != q['number']:
            continue
        next_page, next_col = (page, 1) if col == 0 else (page+1, 0)
        if next_page not in pages:
            continue
        following = pages[next_page]
        path = (resolve_source(source, following['file'])).resolve()
        if source not in path.parents:
            raise ValueError('source path escapes input')
        if path not in cache:
            cache[path] = read_image(path)
        image = cache[path]
        with Image.open(path) as im:
            info = layout(im)
        if info['columns'] != 2:
            continue
        left, right = (0, info['gutter']) if next_col == 0 else (info['gutter'], 1)
        upcoming = [r for r in following['regions'] if r['col'] == next_col]
        limit = upcoming[0]['numberBox'][1] if upcoming else .94
        candidates = leading_answer_candidates(image, markers, left, right, .08, limit)
        strong = [a for a in candidates if a['value'] is not None and a['score'] is not None
                  and a['score'] >= .70]
        if len(strong) != 1:
            continue
        a = strong[0]
        if needs_leading_marker:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            h, w = gray.shape
            labels = template_hits(gray, read_gray(markers/'explanation.png'), .75)
            if not any(left <= label['box'][0]/w < right
                       and .08 <= label['box'][1]/h < a['box'][1]
                       for label in labels):
                continue
        box = trim_detached_top_speck(image, [left, .08, right, min(limit, a['box'][3]+.002)])
        area = fragment(next_page, following['file'], box, 'explanation',
                        'unresolved-last-question-to-leading-answer-candidate')
        with Image.open(path) as im:
            w, h = im.size
            pixels = [round(v*(w if i%2==0 else h)) for i,v in enumerate(box)]
            name = f"p{page:05}-c{col}-q{q['number']:02}-continuation.png"
            im.crop(tuple(pixels)).save(output / 'review-crops' / name)
        area.update(originalPixelBox=pixels, reviewCrop='review-crops/'+name)
        q['solution_regions'].append(area)
        q['answer_region'] = [dict(page=next_page, source=following['file'], box=a['box'],
            value=a['value'], score=a['score'], margin=a['margin'], ownership='unverified',
            method='leading-answer-candidate')]
        q['answer'] = a['value']
        q['source_pages'] = sorted(set(q['source_pages']) | {next_page})
        q['issues'].append('recovered-solution-ownership-unverified')
        q['validation_status'] = 'REVIEW'
        changed.append([page, q['number'], next_page, next_col])
    data['unresolvedContinuations'] = {'changed': changed, 'warnings': diagnostics, 'status': 'REVIEW'}
    (output/'ownership.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')
    return data['unresolvedContinuations']


def main():
    p = argparse.ArgumentParser()
    for name in ('source', 'markers', 'visual', 'ownership', 'output'):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    print(json.dumps(recover(a.source, a.markers, a.visual, a.ownership, a.output)))


if __name__ == '__main__':
    main()
