"""Converter-wide review decisions. Candidate analysis never grants approval."""
from collections import Counter, defaultdict
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import re
import uuid

import bank
from recovery.banks import comparison_key, normalize_round, positive_int
from v2.store import Store, digest

FIELDS = ('certificate', 'year', 'round', 'subject')
DUPLICATE = '같은 시험·과목의 중복 번호'
SAME_AREA = '다른 문항과 같은 문제 영역'
NO_REVIEW = '원문 대조 및 검수자 확인 필요'
INVALID_REVIEW = '저장된 검수 정보 불일치'
INVALID_KEY = '시험 정보 확인 필요'
BAD_ID = '문항 식별자 또는 버전 확인 필요'
ID_PATTERN = re.compile(r'[A-Za-z0-9_-]{1,128}')
RESERVED = {'constructor', '__proto__', 'prototype', 'hasOwnProperty', 'toString', 'valueOf',
            'isPrototypeOf', 'propertyIsEnumerable', 'toLocaleString', '__defineGetter__',
            '__defineSetter__', '__lookupGetter__', '__lookupSetter__'}


def item_key(q):
    key = comparison_key(q, {})
    if key is None or not positive_int(q.get('number')):
        return None
    if not re.fullmatch(r'[1-9]\d*(?:·[1-9]\d*)?회(?: 통합)?', key[3]):
        return None
    return key


def area_key(q):
    if not q.get('areas'):
        return None
    return tuple((page, tuple(box)) for page, box in q['areas'])


def item_id(proj, q):
    """Re-detection of the same numbered region in the same source keeps its identity."""
    data = digest([proj['pdfId'], q['page'], q['number'], q['areas']])
    return str(uuid.uuid5(uuid.NAMESPACE_URL, 'cbt-study:candidate:' + data))


def assess(proj):
    """Return a local report without absolute source paths, answer keys or page text."""
    questions = proj['questions']
    keys = [item_key(q) for q in questions]
    counts = Counter(keys)
    ids = Counter(q['id'] for q in questions)
    areas = Counter(area_key(q) for q in questions)
    reasons = Counter()
    numbers = defaultdict(set)
    rows = []
    for i, (q, key) in enumerate(zip(questions, keys)):
        issues = []
        if key is None:
            issues.append(INVALID_KEY)
        else:
            numbers[key[:-1]].add(int(key[-1]))
            if counts[key] != 1:
                issues.append(DUPLICATE)
        if (not isinstance(q['id'], str) or not ID_PATTERN.fullmatch(q['id'])
                or q['id'] in RESERVED or not positive_int(q.get('rev'))):
            issues.append(BAD_ID)
        if ids[q['id']] != 1:
            issues.append('중복 문항 ID')
        if q['areas'] and areas[area_key(q)] != 1:
            issues.append(SAME_AREA)
        if not positive_int(q['page']) or (q['areas'] and q['page'] != q['areas'][0][0]):
            issues.append('원문 쪽과 문제 영역 불일치')
        issues.extend(bank.checks(q))
        if q.get('sourceReviewAudit') is not None or q.get('provenance', {}).get('reviewPolicy'):
            issues.append('V3 전용 검수 출력기 사용 필요')
        if q.get('status') != 'ready':
            issues.append(NO_REVIEW)
        elif not bank.manual_review_matches(proj, q):
            issues.append(INVALID_REVIEW if 'manualReview' in q else NO_REVIEW)
        issues.extend(q.get('reasons', []))
        issues = list(dict.fromkeys(str(value) for value in issues if value))
        reasons.update(issues)
        rows.append(dict(index=i, id=q['id'], page=q['page'], number=q['number'],
                         **{field: q.get(field, '') for field in FIELDS},
                         eligible=not issues, issues=issues))
    gaps = []
    for key, seen in sorted(numbers.items()):
        values = sorted(seen)
        for prev, curr in zip(values, values[1:]):
            if curr > prev + 1:
                gaps.append(dict(group=list(key), first=prev + 1, last=curr - 1))
    eligible = sum(row['eligible'] for row in rows)
    return dict(schema=1, total=len(rows), eligible=eligible, held=len(rows) - eligible,
                automaticApproval=False, coverageVerified=False, issues=dict(reasons.most_common()),
                numberGaps=gaps, unrecognizedPages=sorted(set(proj.get('unrecognizedPages', []))),
                rows=rows)


def with_metadata(proj, indices, values):
    """Plan all changes first. If a collision occurs the caller's document is untouched."""
    changes = {key: str(value).strip() for key, value in values.items() if value is not None}
    if not indices or not changes or set(changes) - set(FIELDS):
        raise ValueError('변경할 문항과 시험 정보 항목을 선택하세요.')
    if any(not v or len(v) > 120 or not v.isprintable() for v in changes.values()):
        raise ValueError('시험 정보에 비어 있거나 올바르지 않은 값이 있습니다.')
    if 'year' in changes and not re.fullmatch(r'[0-9]{4}', changes['year']):
        raise ValueError('연도는 네 자리 숫자로 입력하세요.')
    if 'round' in changes and not re.fullmatch(r'[1-9]\d*(?:·[1-9]\d*)?회(?: 통합)?',
                                               normalize_round(changes['round'])):
        raise ValueError('회차를 확인하세요. 예시 1, 2회, 1·2회 통합')
    items = list(proj['questions'])
    changed = []
    for i in sorted(set(indices)):
        if type(i) is not int or not 0 <= i < len(items):
            raise ValueError('검토 목록을 다시 선택하세요.')
        if all(str(items[i].get(k, '')).strip() == v for k, v in changes.items()):
            continue
        item = deepcopy(items[i])
        item.update(changes)
        reasons = ['시험 정보 변경 · 원문과 정답 재검토']
        if item['status'] != 'ready':
            reasons.extend(item.get('reasons', []))
        bank.require_review(item, list(dict.fromkeys(reasons)))
        items[i] = item
        changed.append(i)
    keys = Counter(item_key(q) for q in items)
    for i in changed:
        key = item_key(items[i])
        if key and keys[key] > 1:
            raise ValueError(f"{items[i]['number']}번 · {DUPLICATE}")
    return dict(proj, questions=items), changed


def layout(q):
    """A portable one-page template is geometry only, never answers, metadata or evidence."""
    if not q.get('areas') or any(p != q['page'] for p, _ in q['areas'] + q['solutions']):
        raise ValueError('한 쪽에 들어 있는 문항을 선택하세요.')
    return checked_layout(dict(schema='cbt-layout-v1',
                               **{k: [list(box) for _, box in q[k]] for k in ('areas', 'solutions')}))


def checked_layout(obj):
    if (not isinstance(obj, dict) or set(obj) != {'schema', 'areas', 'solutions'}
            or obj['schema'] != 'cbt-layout-v1' or not obj['areas']):
        raise ValueError('문제·해설 영역 규칙 파일이 아닙니다.')
    for field in ('areas', 'solutions'):
        if not isinstance(obj[field], list) or len(obj[field]) > 100:
            raise ValueError('영역 수를 확인하세요.')
        for box in obj[field]:
            if (not isinstance(box, list) or len(box) != 4
                    or any(type(n) not in (int, float) or not 0 <= n <= 1 for n in box)
                    or min(box[2] - box[0], box[3] - box[1]) < .012):
                raise ValueError('영역 위치나 크기를 확인하세요.')
    for x, y, r, b in obj['areas']:
        for a, c, d, e in obj['solutions']:
            if min(r, d) > max(x, a) and min(b, e) > max(y, c):
                raise ValueError('문제와 해설 영역이 겹칩니다.')
    return obj


def apply_layout(proj, obj, pages, meta, first_number, kind='choice'):
    checked_layout(obj)
    if not positive_int(first_number) or kind not in ('choice', 'written', 'calculation'):
        raise ValueError('시작 문항 번호와 문항 유형을 확인하세요.')
    items = list(proj['questions'])
    existing = {area_key(q) for q in items}
    for offset, page in enumerate(pages):
        if not positive_int(page):
            raise ValueError('원본 쪽을 확인하세요.')
        q = bank.question(first_number + offset, [page, obj['areas'][0]], meta)
        q.update({k: [[page, list(box)] for box in obj[k]] for k in ('areas', 'solutions')})
        q.update(type=kind, status='review', manualEdited=True,
                 reasons=['영역 규칙 적용 · 문제 번호·경계와 정답 확인'])
        if kind != 'choice':
            q['options'] = []
        key = area_key(q)
        if key in existing:
            continue
        existing.add(key)
        q['id'] = item_id(proj, q)
        items.append(q)
    return dict(proj, questions=items)


def scan_page(proj, doc, page, cols, meta, kind, cache_dir, *, fresh=False):
    # A verified PDF is already open. Validate the JPG bytes even when reusing a cache entry.
    if not positive_int(page) or page > len(doc):
        raise ValueError('원본 쪽 범위를 확인하세요.')
    if isinstance(doc, bank.JpgDocument):
        path, expected = doc.pages[page - 1]
        if bank.fingerprint(path) != expected:
            raise ValueError(f'{page}쪽 원본 이미지가 변경됐습니다.')
    references = [q for q in proj['questions'] if q['status'] == 'ready' and q['solutions']]
    key = 'page:' + digest(['scan-v1', proj['pdfId'], page, cols, meta, kind,
                             [q['solutions'][0] for q in references]])
    with closing(Store(Path(cache_dir))) as store:
        result = None if fresh else store.get(key)
        cached = result is not None
        if not cached:
            result = bank.detect(doc, page, cols, meta, references)
            store.put(key, result)
    for q in result:
        if q['page'] != page:
            raise ValueError('탐지 캐시의 쪽이 다릅니다. 새로 탐지하세요.')
        q.update(id=item_id(proj, q), status='review', type=kind)
        q.pop('manualReview', None)
        q.pop('provenance', None)
        q.pop('manualEdited', None)
        if kind != 'choice':
            q.update(options=[], answer=dict(kind='unknown', ids=[], page=None),
                     reasons=['원문 답안 확인 필요'])
    return result, cached


def merge_candidates(proj, candidates, page=None):
    """Never replace a corrected/approved crop or discard a distinct same-number subject."""
    items = list(proj['questions'])
    ids = {q['id'] for q in items}
    areas = {area_key(q) for q in items}
    for item in candidates:
        key = area_key(item)
        if item['id'] not in ids and key not in areas:
            items.append(item)
            ids.add(item['id'])
            areas.add(key)
    result = dict(proj, questions=items)
    if page is not None:
        missed = set(proj.get('unrecognizedPages', []))
        if candidates:
            missed.discard(page)
        else:
            missed.add(page)
        result.update(cursor=page + 1, unrecognizedPages=sorted(missed))
    return result
