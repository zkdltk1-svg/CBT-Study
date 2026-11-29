"""Generate review-only question fragments for an unresolved column transition."""
from v3.source_files import resolve_source
import argparse
import copy
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from v3.ownership import fragment
from v3.visual import layout, read_gray, read_image, template_hits
from v3.continuations import leading_answer_candidates


def trim_detached_footer(image, box):
    """Drop only detached ink in the lower page band; keep uncertain cases."""
    h, w = image.shape[:2]
    x0, y0, x1, y1 = box
    left, right = round((x0 + .025 * (x1-x0))*w), round((x1 - .025 * (x1-x0))*w)
    top, bottom = round(y0*h), round(y1*h)
    gray = cv2.cvtColor(image[top:bottom, left:right], cv2.COLOR_BGR2GRAY)
    active = (gray < 175).sum(axis=1) >= 4
    # A footer must start low on the page after a conspicuous empty interval.
    runs = []
    start = None
    for i, val in enumerate(active):
        if val and start is None:
            start = i
        if not val and start is not None:
            runs.append((start, i)); start = None
    if start is not None:
        runs.append((start, len(active)))
    # The repeated year badge is a dense, approximately circular connected
    # component. Inspect beyond the candidate crop so a clipped badge is not
    # mistaken for ordinary text. It is corroboration, not a page identifier.
    band_top = round(.89 * h)
    footer_gray = cv2.cvtColor(image[band_top:, left:right], cv2.COLOR_BGR2GRAY)
    count, _, stats, _ = cv2.connectedComponentsWithStats((footer_gray < 175).astype(np.uint8))
    badge_tops = []
    for x, y, cw, ch, area in stats[1:count]:
        if (.012*h <= cw <= .045*h and .012*h <= ch <= .045*h
                and .75 <= cw / ch <= 1.3 and area / (cw * ch) >= .55):
            # A short gap needs additional evidence of the adjacent footer
            # inscription: several small components beside the badge.
            neighbours = sum(1 for sx, sy, sw, sh, sa in stats[1:count]
                             if sx >= x + cw and 0 <= sy - y <= .04*h
                             and .004*h <= sh <= .022*h and sa >= .000015*h*w)
            badge_tops.append((band_top + y, neighbours))
    for a, b in zip(runs, runs[1:]):
        gap = b[0] - a[1]
        badge = any(abs((top + b[0]) - y) <= .004*h for y, _ in badge_tops)
        labelled_badge = any(abs((top + b[0]) - y) <= .004*h and n >= 3
                             for y, n in badge_tops)
        if top + b[0] >= .91*h and (gap >= .025*h or (gap >= .012*h and badge)
                                   or (gap >= .0035*h and labelled_badge)):
            # Pale explanation bars may extend below dark text; keep them too.
            pale = (gray[a[1]:b[0]] < 240).sum(axis=1) >= 12
            pale_rows = np.flatnonzero(pale)
            content_end = a[1] + (int(pale_rows[-1]) + 1 if len(pale_rows) else 0)
            trimmed = (top + content_end + max(2, round(.003*h))) / h
            if y0 < trimmed < y1:
                return [x0, y0, x1, trimmed]
    return box


def recover(source, markers, visual, ownership, output):
    source, output = source.resolve(), output.resolve()
    if output.exists() or source == output or source in output.parents:
        raise ValueError('output exists or is inside source')
    pages = {p['index']: p for p in json.loads(visual.read_text(encoding='utf8'))['pages']}
    records = json.loads(ownership.read_text(encoding='utf8'))
    original_records=copy.deepcopy(records['questions'])
    images, layouts, added = {}, {}, 0

    def image(page):
        if page not in images:
            images[page] = read_image(resolve_source(source, pages[page]['file']))
        return images[page]

    def page_layout(page):
        if page not in layouts:
            pil = Image.fromarray(cv2.cvtColor(image(page), cv2.COLOR_BGR2RGB))
            layouts[page] = layout(pil)
            pil.close()
        return layouts[page]

    output.mkdir(parents=True)
    (output / 'review-crops').mkdir()
    marker = read_gray(markers / 'explanation.png')
    for q in records['questions']:
        if q['question_regions']:
            continue
        page, col = q['page'], q['col']
        if page in pages:
            from v3.unmarked_explanation import propose
            proposal=propose(source,markers,pages[page],q,image(page),page_layout(page))
            if proposal:
                q['question_regions']=proposal['question'];q['solution_regions']=proposal['solution']
                q['answer_region']=[proposal['answer']];q['answer']=proposal['answer']['value']
                q['unmarkedExplanationEvidence']=proposal['evidence']
                for field in ('question_regions','solution_regions'):
                    for i,area in enumerate(q[field]):
                        with Image.open(resolve_source(source, area['source'])) as original:
                            ow,oh=original.size;pixels=[round(v*(ow if j%2==0 else oh)) for j,v in enumerate(area['box'])]
                            name=f'p{page:05}-q{q["number"]}-{field}-{i}-unmarked.png'
                            original.crop(pixels).save(output/'review-crops'/name)
                            area.update(originalPixelBox=pixels,reviewCrop='review-crops/'+name)
                q['issues'].append('unmarked-explanation-candidate-requires-source-review');added+=1
                continue
        next_page, next_col = (page, 1) if col == 0 else (page + 1, 0)
        if page not in pages or next_page not in pages:
            continue
        here, following = pages[page], pages[next_page]
        here_layout, following_layout = page_layout(page), page_layout(next_page)
        # One unnumbered full-width explanation page may continue into the
        # following page's leading column. Bound this to exactly two pages,
        # a strong opening badge and one terminal answer before the next number.
        if (col==1 and here_layout.get('columns')==2 and following_layout.get('columns')==1
                and not following['numbers'] and not following['regions']
                and not q['solution_regions'] and next_page+1 in pages
                and [r for r in here['regions'] if r['col']==col][-1]['number']==q['number']):
            terminal=pages[next_page+1];info=page_layout(next_page+1)
            im=image(next_page);h,w=im.shape[:2]
            badges=[m for m in template_hits(cv2.cvtColor(im,cv2.COLOR_BGR2GRAY),marker,.9)
                    if m['box'][0]/w<.25 and .08<m['box'][1]/h<.2]
            starts=[n for n in terminal['numbers'] if n['col']==0]
            if info.get('columns')==2 and starts and len(badges)==1:
                limit=min(n['box'][1] for n in starts)
                answers=leading_answer_candidates(image(next_page+1),markers,0,info['gutter'],.08,limit)
                inside=leading_answer_candidates(im,markers,0,1,.08,.94)
                if len(answers)==1 and not inside and answers[0]['score']>=.75 and answers[0]['margin']>=.1:
                    answer=answers[0]
                    qbox=trim_detached_footer(image(page),[here_layout['gutter'],
                        max(0,q['validation_evidence']['numberBox'][1]-.012),1,.94])
                    q['question_regions']=[fragment(page,here['file'],qbox,'question-and-choices',
                        'last-number-before-full-width-explanation')]
                    q['solution_regions']=[fragment(next_page,following['file'],
                        [0,badges[0]['box'][1]/h-.005,1,.94],'explanation-full-width',
                        'strong-badge-no-intervening-number-or-answer'),
                        fragment(next_page+1,terminal['file'],[0,.08,info['gutter'],answer['box'][3]+.002],
                        'explanation-continuation','terminal-answer-before-next-question')]
                    q['answer_region']=[dict(answer,page=next_page+1,source=terminal['file'],
                        ownership='unverified',method='bounded-full-width-continuation')]
                    q['answer']=answer['value']
                    for kind in ('question_regions','solution_regions'):
                        for i,area in enumerate(q[kind]):
                            with Image.open(resolve_source(source, area['source'])) as original:
                                ow,oh=original.size
                                pixels=[round(v*(ow if j%2==0 else oh)) for j,v in enumerate(area['box'])]
                                name=f'p{page:05}-q{q["number"]}-{kind}-{i}-wide.png'
                                original.crop(pixels).save(output/'review-crops'/name)
                                area.update(originalPixelBox=pixels,reviewCrop='review-crops/'+name)
                    q['issues'].append('bounded-full-width-continuation-requires-review')
                    q['validation_status']='REVIEW';added+=1
                    continue
        # A wide explanation-only page can follow a two-column question page.
        # Reuse its existing leading answer/solution link as evidence; never
        # infer a link or approval from the page layout alone.
        if (col == 1 and here_layout.get('columns') == 2
                and following_layout.get('columns') == 1
                and not following['regions'] and len(q['solution_regions']) == 1
                and len(q['answer_region']) == 1
                and q['solution_regions'][0]['page'] == next_page
                and q['answer_region'][0]['page'] == next_page
                and any(r['col'] == col for r in here['regions'])
                and [r for r in here['regions'] if r['col'] == col][-1]['number'] == q['number']):
            x0, x1 = here_layout['gutter'], 1
            top = max(0, q['validation_evidence']['numberBox'][1] - .012)
            box = trim_detached_footer(image(page), [x0, top, x1, .94])
            area = fragment(page, here['file'], box, 'question-and-choices',
                            'last-question-before-linked-single-column-explanation')
            with Image.open(resolve_source(source, area['source'])) as original:
                ow, oh = original.size
                pixels = [round(box[i] * (ow if i % 2 == 0 else oh)) for i in range(4)]
                name = f"p{page:05}-c{col}-q{q['number']:02}-question-wide-following.png"
                original.crop(tuple(pixels)).save(output / 'review-crops' / name)
                area.update(originalPixelBox=pixels, reviewCrop='review-crops/' + name)
            q['question_regions'] = [area]
            q['issues'].append('recovered-question-before-wide-explanation-unverified')
            q['validation_status'] = 'REVIEW'
            added += 1
            continue
        if here_layout.get('columns') != 2 or following_layout.get('columns') != 2:
            continue
        # The next question bounds the only admissible leading continuation.
        upcoming = [r for r in following['regions'] if r['col'] == next_col]
        limit = upcoming[0]['numberBox'][1] if upcoming else .94
        im = image(next_page); h, w = im.shape[:2]
        gutter = following_layout['gutter']
        left, right = (0, gutter) if next_col == 0 else (gutter, 1)
        gray = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        # Explanation badges start near the reading column's leading edge;
        # answer glyphs and boxed choice references deeper in a column can
        # otherwise look like duplicate badges and prevent recovery.
        labels = [m for m in template_hits(gray, marker, .75)
                  if left <= m['box'][0] / w < left + .25 * (right - left)
                  and .08 < m['box'][1] / h < limit]
        if len(labels) > 1:
            ranked=sorted(labels,key=lambda m:m['score'],reverse=True)
            # Circuit junctions resemble the round badge, but lack its glyphs.
            if ranked[0]['score']>=.9 and ranked[0]['score']-ranked[1]['score']>=.1:
                labels=ranked[:1]
        if len(labels) != 1:
            continue
        split = labels[0]['box'][1] / h
        here_gutter = here_layout['gutter']
        x0, x1 = (0, here_gutter) if col == 0 else (here_gutter, 1)
        top = max(0, q['validation_evidence']['numberBox'][1] - .012)
        question_box = trim_detached_footer(image(page), [x0, top, x1, .94])
        regions = [fragment(page, here['file'], question_box,
                            'question-and-choices', 'unresolved-number-to-column-end')]
        # A nonblank leading portion can contain the remaining choices; keep it
        # separate from the explanation, without asserting ownership or safety.
        y0, y1 = round(.08*h), round(split*h)
        x_start, x_end = round(left*w), round(right*w)
        # A full-width heading may precede the first body column on an exam
        # opening page. If its dense rule is followed by whitespace, discard
        # only that detached header when seeking a leading continuation.
        leading = gray[y0:y1, x_start:x_end] < 180
        dense = np.flatnonzero(leading.sum(axis=1) > .45 * (x_end-x_start))
        if len(dense):
            start_gap = int(dense[-1]) + 1
            row_ink = leading.sum(axis=1) >= 4
            run = 0
            for pos in range(start_gap, len(row_ink)):
                run = run + 1 if not row_ink[pos] else 0
                if run >= .012*h:
                    y0 = y0 + pos + 1
                    break
        if y1 > y0 and (gray[y0:y1, x_start:x_end] < 180).sum() > 100:
            regions.append(fragment(next_page, following['file'], [left, y0/h, right, split],
                                    'question-and-choices-continuation', 'leading-content-before-explanation'))
        for n, region in enumerate(regions):
            with Image.open(resolve_source(source, region['source'])) as original:
                ow, oh = original.size
                pixels = [round(region['box'][i] * (ow if i % 2 == 0 else oh)) for i in range(4)]
                name = f"p{page:05}-c{col}-q{q['number']:02}-question-{n}.png"
                original.crop(tuple(pixels)).save(output / 'review-crops' / name)
                region.update(originalPixelBox=pixels, reviewCrop='review-crops/' + name)
        q['question_regions'] = regions
        if not q['solution_regions']:
            answers = leading_answer_candidates(im, markers, left, right, split, limit)
            rejected=[a for a in answers if (a.get('score') or 0)<.5 and
                      (a['box'][0]-left)/(right-left)<.55]
            q['recoveryRejectedMarks']=rejected
            answers=[a for a in answers if a not in rejected]
            if len(answers) == 1 and answers[0]['value'] is not None:
                candidate = answers[0]
                end = min(limit, candidate['box'][3] + .002)
                area = fragment(next_page, following['file'], [left, max(.0, split-.005), right, end],
                                'explanation', 'leading-explanation-and-single-answer-candidate')
                with Image.open(resolve_source(source, area['source'])) as original:
                    ow, oh = original.size
                    pixels = [round(area['box'][i] * (ow if i % 2 == 0 else oh)) for i in range(4)]
                    name = f"p{page:05}-c{col}-q{q['number']:02}-solution-recovered.png"
                    original.crop(tuple(pixels)).save(output / 'review-crops' / name)
                    area.update(originalPixelBox=pixels, reviewCrop='review-crops/' + name)
                q['solution_regions'] = [area]
                q['answer_region'] = [dict(page=next_page, source=following['file'],
                    box=candidate['box'], value=candidate['value'], score=candidate['score'],
                    margin=candidate['margin'], ownership='unverified',
                    method='leading-answer-candidate')]
                q['answer'] = candidate['value']
        if len(regions) > 1:
            continuation = regions[-1]
            for n, area in enumerate(q['solution_regions']):
                if (area['page'] == continuation['page'] and area['source'] == continuation['source']
                        and area['box'][1] < split < area['box'][3]):
                    area['box'][1] = split
                    area['evidence'] += '; exclude-recovered-question-continuation'
                    with Image.open(resolve_source(source, area['source'])) as original:
                        ow, oh = original.size
                        pixels = [round(area['box'][i] * (ow if i % 2 == 0 else oh)) for i in range(4)]
                        name = f"p{page:05}-c{col}-q{q['number']:02}-solution-{n}.png"
                        original.crop(tuple(pixels)).save(output / 'review-crops' / name)
                        area.update(originalPixelBox=pixels, reviewCrop='review-crops/' + name)
        q['issues'].append('recovered-question-boundaries-and-ownership-unverified')
        q['validation_status'] = 'REVIEW'
        added += 1
    for before,q in zip(original_records,records['questions']):
        if any(before[k]!=q[k] for k in ('question_regions','solution_regions','answer_region')):
            q['recoveryHistory']=q.get('recoveryHistory',[])+[dict(stage='question-region-recovery',
                before={k:len(before[k]) for k in ('question_regions','solution_regions','answer_region')},
                after={k:len(q[k]) for k in ('question_regions','solution_regions','answer_region')},
                regions=[dict(page=a['page'],source=a['source'],box=a['box'],evidence=a.get('evidence'))
                         for a in q['question_regions']+q['solution_regions']],
                rejectedMarks=q.get('recoveryRejectedMarks',[]),status='REVIEW')]
            if q.get('unmarkedExplanationEvidence'):
                q['recoveryHistory'][-1]['unmarkedExplanationEvidence']=q['unmarkedExplanationEvidence']
            q['source_pages']=sorted({q['page']}|{a['page'] for k in
                ('question_regions','solution_regions','answer_region') for a in q[k]})
    records['recovery'] = dict(added=added, status='REVIEW',
                               limitations=['candidate fragments may include footer or unrelated content',
                                            'explanation and answer ownership unverified'])
    (output / 'ownership.json').write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf8')
    return records['recovery']


def main():
    parser = argparse.ArgumentParser()
    for name in ('source', 'markers', 'visual', 'ownership', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(recover(args.source, args.markers, args.visual, args.ownership, args.output)))


if __name__ == '__main__':
    main()
