"""Audit missing explanation slots between existing question/answer anchors.

This repairs candidate geometry, never approves a bank. Empty space alone is
not ownership evidence: numbered regions, other owners and printed markers
must agree with the reading-order path before a fragment is inserted.
"""
from v3.source_files import resolve_source
import cv2
from PIL import Image

from v3.continuations import leading_answer_candidates
from v3.ownership import fragment
from v3.recover_questions import trim_detached_footer
from v3.survey import layout
from v3.trim_solutions import trim_detached_top_speck
from v3.visual import read_image, read_gray, template_hits


def overlaps(a, b):
    return (min(a[2], b[2]) - max(a[0], b[0]) > .002
            and min(a[3], b[3]) - max(a[1], b[1]) > .002)


class GapAudit:
    def __init__(self, source, markers, pages, questions):
        self.source, self.markers = source, markers
        self.pages, self.questions = pages, questions
        self.images, self.layouts, self.hits = {}, {}, {}

    def image(self, page):
        if page not in self.images:
            path = (resolve_source(self.source, self.pages[page]['file'])).resolve()
            if self.source not in path.parents:
                raise ValueError('source path escapes input')
            self.images[page] = read_image(path)
        return self.images[page]

    def info(self, page):
        if page not in self.layouts:
            with Image.fromarray(self.image(page)) as im:
                self.layouts[page] = layout(im)
        return self.layouts[page]

    def labels(self, page, name):
        key = page, name
        if key not in self.hits:
            image = self.image(page)
            h, w = image.shape[:2]
            hits = template_hits(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY),
                                 read_gray(self.markers / (name + '.png')), .75)
            self.hits[key] = [[v / (w if i % 2 == 0 else h)
                               for i, v in enumerate(hit['box'])] for hit in hits]
        return self.hits[key]

    def slot(self, area):
        page = area['page']
        if page not in self.pages or self.info(page)['columns'] != 2:
            return None
        gutter = self.info(page)['gutter']
        x0, _, x1, _ = area['box']
        if x0 < gutter - .04 and x1 > gutter + .04:
            return None
        return page * 2 + int((x0 + x1) / 2 > gutter)

    def strong_opening(self, page, left, right, top, bottom):
        image=self.image(page);h,w=image.shape[:2]
        hits=template_hits(cv2.cvtColor(image,cv2.COLOR_BGR2GRAY),
                           read_gray(self.markers/'explanation.png'),.9)
        return [[v/(w if i%2==0 else h) for i,v in enumerate(a['box'])] for a in hits
                if left<=a['box'][0]/w<left+.25*(right-left) and top<=a['box'][1]/h<bottom]

    def path_slots(self, area):
        slot=self.slot(area)
        if slot is not None:return [slot]
        page=area['page'];record=self.pages.get(page,{})
        if (page in self.pages and self.info(page)['columns']==1 and not record.get('numbers')
                and not record.get('regions')
                and area['box'][0]==0 and area['box'][2]==1
                and len(self.strong_opening(page,0,1,area['box'][1]-.006,area['box'][1]+.02))==1):
            return [page*2,page*2+1]
        return []

    def answer_slot(self, q, answer):
        slot=self.slot(answer)
        if slot is not None:return slot
        # A genuine number-free full-width explanation consumes both reading
        # slots. Its answer belongs to the terminal slot, not an invented column.
        for area in q['solution_regions']:
            if (area['page']==answer['page'] and area['source']==answer['source']
                    and overlaps(area['box'],answer['box']) and len(self.path_slots(area))==2):
                return answer['page']*2+1
        return None

    def propose(self, q):
        solutions = q['solution_regions']
        if not solutions or not q['question_regions']:
            return [], []
        slots = [self.slot(a) for a in solutions]
        tail = q['question_regions'][-1]
        tail_slot = self.slot(tail)
        if tail_slot is None or any(s is None for s in slots):
            expanded=[s for a in solutions for s in self.path_slots(a)]
            if (tail_slot is not None and all(self.path_slots(a) for a in solutions)
                    and expanded==list(range(tail_slot+1,expanded[-1]+1))):
                return [], []
            # Preserve existing wide-page candidates, but never silently treat
            # an unauditable cross-page path as complete.
            if len(solutions) > 1 or solutions[0]['page'] != tail['page']:
                a = next((a for a in [tail, *solutions] if self.slot(a) is None), tail)
                return [], [dict(page=a['page'], column=None, source=a['source'], box=a['box'],
                    reasons=['continuation-layout-or-source-not-auditable'], status='REVIEW')]
            return [], []
        requests = []
        # A recovered question can end at the explanation badge in a later
        # column, while ownership already contains ONLY the final answer page.
        if tail_slot < slots[0]:
            first = solutions[0]
            begins_at_marker = any(overlaps(a, first['box'])
                and abs(a[1] - first['box'][1]) < .03
                for a in self.labels(first['page'], 'explanation'))
            if not begins_at_marker:
                if tail['box'][3] < .94:
                    next_page,next_col=divmod(tail_slot+1,2)
                    detached_end=False
                    if next_page in self.pages and self.info(next_page)['columns']==2:
                        gutter=self.info(next_page)['gutter']
                        lo,hi=(0,gutter) if next_col==0 else (gutter,1)
                        opening=self.strong_opening(next_page,lo,hi,.08,.15)
                        original=[*tail['box'][:3],.94]
                        trimmed=trim_detached_footer(self.image(tail['page']),original)
                        detached_end=(len(opening)==1 and trimmed[3]<.94
                            and abs(trimmed[3]-tail['box'][3])<.003
                            and not self.strong_opening(tail['page'],tail['box'][0],tail['box'][2],tail['box'][3]-.006,.94))
                    if not detached_end:
                        requests.append((tail_slot, tail['box'][3], True))
                requests.extend((s, .08, False) for s in range(tail_slot + 1, slots[0]))
        for left, right in zip(slots, slots[1:]):
            requests.extend((s, .08, False) for s in range(left + 1, right))
        if not requests:
            return [], []

        def warning(page, col, box, reasons):
            return dict(page=page, column=col, source=self.pages.get(page, {}).get('file'),
                        box=box, reasons=sorted(set(reasons)), status='REVIEW')

        warnings, proposed = [], []
        answers = q['answer_region']
        anchor_ok = (len(answers) == 1 and answers[0].get('value') is not None
                     and self.slot(answers[0]) == slots[-1]
                     and overlaps(solutions[-1]['box'], answers[0]['box'])
                     and slots == sorted(slots))

        def inside_path(p, col, box):
            position = p * 2 + col
            return (tail_slot <= position <= slots[-1]
                    and (position > tail_slot or box[3] > tail['box'][3] + .002)
                    and (position < slots[-1] or box[1] < solutions[-1]['box'][3]))

        for s, top, starts in requests:
            page, col = divmod(s, 2)
            reasons = []
            if page not in self.pages:
                warnings.append(warning(page, col, None, ['missing-source-page']))
                continue
            info = self.info(page)
            left, right = (0, info['gutter']) if col == 0 else (info['gutter'], 1)
            opening=[]
            if not starts and s==tail_slot+1 and tail['box'][3]>=.85:
                opening=self.strong_opening(page,left,right,.08,.15)
                if len(opening)==1:
                    top=opening[0][1];starts=True
            box = [left, top, right, .94]
            if not anchor_ok:
                reasons.append('missing-or-conflicting-terminal-answer-anchor')
            if info['columns'] != 2:
                reasons.append('ambiguous-column-layout')
            # Check the entire path after the owner's last question fragment,
            # including the answer's column. A different question anywhere in
            # the path invalidates the presumed owner of the missing piece.
            for p in range(tail['page'], solutions[-1]['page'] + 1):
                if p not in self.pages:
                    reasons.append('missing-source-page')
                    continue
                records = self.pages[p].get('regions', [])
                records = records + self.pages[p].get('numbers', [])
                for r in records:
                    if r.get('col') not in (0, 1) or not r.get('numberBox', r.get('box')):
                        continue
                    rs = p * 2 + r['col']
                    rb = r.get('numberBox', r.get('box'))
                    if (p, r['col'], r.get('number')) == (q['page'], q['col'], q['number']):
                        continue
                    if (tail_slot <= rs <= slots[-1]
                            and (rs > tail_slot or rb[1] >= tail['box'][3])
                            and (rs < slots[-1] or rb[1] < solutions[-1]['box'][3])):
                        reasons.append('intervening-question')
                if (self.markers / 'subject-heading.png').exists():
                    for heading in self.labels(p, 'subject-heading'):
                        col_at_heading = int((heading[0] + heading[2]) / 2 > self.info(p)['gutter'])
                        if inside_path(p, col_at_heading, heading):
                            reasons.append('intervening-subject-heading')
            for other in self.questions:
                if other is q:
                    continue
                for a in other['question_regions'] + other['solution_regions'] + other['answer_region']:
                    if a['page'] == page and overlaps(a['box'], box):
                        reasons.append('region-owned-by-another-question')
            if leading_answer_candidates(self.image(page), self.markers, left, right, top, .94):
                reasons.append('intervening-answer-marker')
            labels = [a for a in self.labels(page, 'explanation')
                      if left <= a[0] < left + .25 * (right - left)
                      and top - .006 <= a[1] < .94]
            if opening:
                # A strong registered badge can disambiguate weak circuit
                # junction matches, but a second strong badge still blocks.
                labels=self.strong_opening(page,left,right,top-.006,.94)
            if starts:
                if len(labels) != 1 or abs(labels[0][1] - top) > .006:
                    reasons.append('missing-or-ambiguous-explanation-start-marker')
            elif labels:
                reasons.append('unexpected-explanation-start-marker')
            if not (self.markers / 'subject-heading.png').exists():
                reasons.append('subject-heading-template-unavailable')
            elif any(overlaps(a, box) for a in self.labels(page, 'subject-heading')):
                reasons.append('intervening-subject-heading')
            image = self.image(page)
            h, w = image.shape[:2]
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            # A full-page rule in the proposed body may be an exam heading.
            if ((gray[round(top*h):round(.94*h)] < 175).sum(axis=1) > .65*w).any():
                reasons.append('full-width-heading-or-rule')
            if reasons:
                warnings.append(warning(page, col, box, reasons))
                continue
            box = trim_detached_top_speck(image, trim_detached_footer(image, box))
            roi = gray[round(box[1]*h):round(box[3]*h), round(left*w):round(right*w)]
            if (roi < 175).sum() < 100:
                warnings.append(warning(page, col, box, ['no-body-content']))
                continue
            area = fragment(page, self.pages[page]['file'], box,
                            'explanation' if starts else 'explanation-continuation',
                            'reading-order-gap; question/explanation/answer-anchors; ownership-unverified')
            area['connectionEvidence'] = dict(column=col, startsAtExplanationMarker=starts,
                terminalAnswer=answers[0], guards=['no-intervening-question', 'no-competing-owner',
                    'no-intervening-answer-or-heading', 'detached-page-furniture-trimmed'])
            proposed.append(area)
        # Never partially bridge an ambiguous multi-column path.
        return ([], warnings) if warnings else (proposed, [])
