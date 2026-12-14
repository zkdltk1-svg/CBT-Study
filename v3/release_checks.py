"""Shared checks for human-reviewed image export. No automatic approvals."""
import hashlib
import io
import re
from pathlib import Path

from PIL import Image, ImageStat

from v3.source_files import refresh_sources, resolve_source


def integer(value, *, label, limit=None):
    if type(value) is not int or value < 1 or (limit and value > limit):
        raise ValueError(f'invalid {label}')
    return value


def printed(value):
    return integer(value, label='printed answer', limit=4)


def subject_name(subject):
    if not isinstance(subject, str) or not subject.strip():
        raise ValueError('reviewed subject required')
    return subject.strip()


def round_key(raw):
    label = str(raw).strip()
    single = re.fullmatch(r'(?:제\s*)?([1-9])(?:\s*회)?(?:\s*\(\d{4}-\d\d-\d\d\))?', label)
    if single:
        return single[1]
    pair = re.fullmatch(r'([1-9])\s*[·~-]\s*([1-9])\s*(?:회\s*통합|combined)', label, re.I)
    if pair and pair[1] < pair[2]:
        return f'{pair[1]}-{pair[2]} combined'
    raise ValueError('invalid exam round')


def check_exam(year, season):
    if not re.fullmatch(r'[1-9]\d{3}', str(year)):
        raise ValueError('invalid exam year')
    return round_key(season)


def same_exam(label, year, season, legacy):
    """Do not match 1 against 10 or 1-2 combined, even when season is a string."""
    if not isinstance(label, str) or not re.match(rf'^{year}(?!\d)', label):
        return False
    rest = label[4:].strip()
    if not rest:
        return season == legacy
    match = re.fullmatch(r'round\s+(.+)', rest, re.I)
    if not match:
        return False
    try:
        return round_key(match[1]) == round_key(season)
    except ValueError:
        return False


def item_key(q):
    return integer(q.get('page'), label='page'), integer(q.get('number'), label='question number')


def indexed(items):
    result = {}
    for item in items:
        key = item_key(item)
        if key in result:
            raise ValueError('duplicate candidate')
        result[key] = item
    return result


def reviewer(decision):
    review = decision.get('extractionReview') or {}
    # Older approvals have no recorded name. Never attribute them to a guessed reviewer.
    name = review.get('reviewer', decision.get('reviewer'))
    if ('reviewer' in decision or 'reviewer' in review) and (not isinstance(name, str) or not name.strip()):
        raise ValueError('reviewer required')
    return name


def checked_pixels(region, size):
    raw = region.get('originalPixelBox')
    if 'box' in region:
        box = region['box']
        if (not isinstance(box, (list, tuple)) or len(box) != 4 or
                not all(type(v) in (float, int) for v in box) or
                not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1)):
            raise ValueError('invalid box')
        px = [round(v * size[i % 2]) for i, v in enumerate(box)]
        if raw is not None and px != raw:
            raise ValueError('recorded pixel coordinates differ')
    else:
        px = raw
    if (not isinstance(px, list) or len(px) != 4 or not all(type(v) is int for v in px)
            or not (0 <= px[0] < px[2] <= size[0] and 0 <= px[1] < px[3] <= size[1])):
        raise ValueError('invalid pixel box')
    return px


def content(image):
    gray = image.convert('L')
    if ImageStat.Stat(gray).stddev[0] < 1 or sum(gray.histogram()[:190]) < 4:
        raise ValueError('blank reviewed fragment cannot be exported')


def check_order(region, position, last_page):
    order = region.get('order', position)
    page = integer(region.get('page'), label='fragment page')
    if type(order) is not int or order != position or page < last_page:
        raise ValueError('invalid fragment order')
    return page


def check_overlap(rectangles):
    for page, left in rectangles['images']:
        for other, right in rectangles['explanations']:
            if (page == other and min(left[2], right[2]) > max(left[0], right[0])
                    and min(left[3], right[3]) > max(left[1], right[1])):
                raise ValueError('question and explanation overlap')


class ReviewSources:
    """Read each file once per item. Bind hashes and crops to those identical bytes."""
    def __init__(self, source):
        refresh_sources()
        self.root = Path(source).resolve()
        self.hashes = {}
        self.payload = {}

    def begin(self):
        self.payload.clear()

    def read(self, name, *expected):
        if name not in self.payload:
            path = resolve_source(self.root, name)
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if self.hashes.setdefault(name, digest) != digest:
                raise ValueError('source changed during export')
            self.payload[name] = data
        if any(h is not None and h != self.hashes[name] for h in expected):
            raise ValueError('source hash mismatch')
        return self.payload[name]

    def image(self, name, *expected):
        return Image.open(io.BytesIO(self.read(name, *expected)))

    def verify(self):
        refresh_sources()
        for name, expected in self.hashes.items():
            with resolve_source(self.root, name).open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
                    raise ValueError('source changed during export')


def confirm_metadata(row, year, season, subject):
    if (str(row.get('year', year)) != str(year)
            or any(round_key(row[f]) != season for f in ('round', 'exam_round') if f in row)
            or subject_name(row.get('subject', subject)) != subject):
        raise ValueError('review exam or subject mismatch')
    if row.get('automaticApproval') or row.get('autoApproved'):
        raise ValueError('automatic approval is not evidence')


def publish(output, originals, bank, payload):
    """Only a complete, verified ZIP can take the reserved output name."""
    from tempfile import TemporaryDirectory
    import json
    import os
    import zipfile

    if not bank['questions'] or set(bank['hashes']) != set(payload):
        raise ValueError('empty or incomplete export')
    data = json.dumps(bank, ensure_ascii=False, separators=(',', ':')).encode('utf8')
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix='.review-') as tmp:
        staged = Path(tmp) / 'review.zip'
        with zipfile.ZipFile(staged, 'x', zipfile.ZIP_STORED) as archive:
            for name, blob in payload.items():
                if hashlib.sha256(blob).hexdigest() != bank['hashes'][name]:
                    raise ValueError('payload changed')
                archive.writestr(name, blob)
            archive.writestr('bank.json', data)
            archive.writestr('bank.sha256', hashlib.sha256(data).hexdigest())
        with zipfile.ZipFile(staged) as archive:
            if archive.testzip() or archive.read('bank.json') != data:
                raise ValueError('corrupt ZIP')
        with staged.open('rb') as stream:
            checksum = hashlib.file_digest(stream, 'sha256').hexdigest()
        originals.verify()
        if os.name == 'nt':
            staged.rename(output)  # No replacement on Windows.
        else:
            os.link(staged, output)
    return checksum
