"""Reissue previously reviewed crops after checking the selected original pages."""
from collections import Counter
from functools import lru_cache
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import uuid
import zipfile

from PIL import Image, ImageChops

from bank import ROOT
from v3.source_files import safe_path


REGISTRY = Path(__file__).with_name('reviewed_bank_registry.json')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def registry_entry(exam):
    return next((entry for entry in read(REGISTRY)['banks']
                 if (entry['year'], entry['round']) == (exam['year'], exam['roundPrinted'])), None)


def issue(proj, exam, output, entry):
    """Return a new ZIP path, the source-matched numbers and per-question holds."""
    if not entry:
        return None, set(), {}
    source = Path(proj['jpgRoot']).resolve()
    output = Path(output).resolve()
    if output == source or source in output.parents:
        raise ValueError('원본 JPG 폴더 밖에 저장하세요.')
    pages = {p['file']: p for p in proj['jpgPages']}
    counts = Counter(Path(name).name for name in pages)
    unique = {Path(name).name: name for name in pages if counts[Path(name).name] == 1}
    archive_path = safe_path(ROOT, entry['file'])
    blob = archive_path.read_bytes()
    if digest(blob) != entry['sha256']:
        raise ValueError('저장된 검수 ZIP 식별값이 다릅니다.')
    reviewed = {}
    if 'coordinates' in entry:
        coords = safe_path(ROOT, entry['coordinates']).read_bytes()
        if digest(coords) != entry['coordinatesSha256']:
            raise ValueError('저장된 원본 검수 좌표가 변경됐습니다.')
        reviewed = {q['number']: q for q in json.loads(coords)}

    trusted, reasons = [], {}
    @lru_cache(maxsize=4)
    def page_image(name, expected):
        relative = name if name in pages else unique.get(name)
        if relative is None:
            raise ValueError(f'검수 원본을 선택 폴더에서 유일하게 찾을 수 없음: {name}')
        if pages[relative]['sha256'] != expected:
            raise ValueError(f'검수 당시와 원본 해시가 다름: {name}')
        data = safe_path(source, relative).read_bytes()
        if digest(data) != expected:
            raise ValueError(f'폴더를 연 뒤 원본이 변경됨: {name}')
        with Image.open(io.BytesIO(data)) as im:
            return im.convert('RGB')

    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        data = archive.read('bank.json')
        if archive.read('bank.sha256').decode().strip() != digest(data):
            raise ValueError('검수 ZIP 문항 목록의 해시가 다릅니다.')
        bank = json.loads(data)
        numbers = [q['number'] for q in bank['questions']]
        if (bank['format'] != 1 or len(numbers) != entry['questions']
                or len(set(numbers)) != len(numbers)
                or not set(numbers) <= set(range(1, exam['expectedQuestions']+1))):
            raise ValueError('저장된 검수 문항 범위가 회차와 다릅니다.')
        for q in bank['questions']:
            n = q['number']
            try:
                season = exam['roundPrinted']
                known_rounds = (season, f'{season}회', f"제{season}회 ({exam['examDatePrinted']})")
                if (q['status'] != 'ready' or q['reasons'] or str(q['year']) != str(exam['year'])
                        or str(q['round']) not in known_rounds or not q['subject']
                        or q['answer']['kind'] != 'single' or len(q['answer']['ids']) != 1
                        or q['answer']['ids'][0] not in q['options'] or not q['answer']['page']):
                    raise ValueError('저장된 검수 상태 또는 정답·회차가 다름')
                if reviewed:
                    item = reviewed[n]
                    checks = ('number','four_options','printed_answer','explanation_order',
                              'diagram_formula_complete','no_neighbor','no_answer_leak','metadata')
                    if not all(item['checks'].get(k) is True for k in checks) or [item['answer']] != q['answer']['ids']:
                        raise ValueError('번호·정답·범위 원문 검수 기록이 불완전함')
                    regions = [dict(kind=a['kind'], order=a['order'], sourceFile=a['source'],
                                    sourceSha256=a['source_sha256'], pixelBox=a['original_pixel_box'],
                                    output=a['output']) for a in item['regions']]
                else:
                    provenance = q['provenance']
                    if provenance.get('validationStatus') != 'REVIEWED_PASS' or provenance.get('automaticApproval') is not False:
                        raise ValueError('이전 원문 검수 근거 없음')
                    regions = provenance['areas']
                if len(regions) != len(q['images']) + len(q['explanations']):
                    raise ValueError('검수 좌표와 이미지 목록의 길이가 다름')
                for field in ('images', 'explanations'):
                    crops = sorted((a for a in regions if a['kind'] == field), key=lambda a: a['order'])
                    if not crops or [a['order'] for a in crops] != list(range(len(q[field]))):
                        raise ValueError('누락되거나 순서가 바뀐 검수 이미지')
                    for name, area in zip(q[field], crops, strict=True):
                        if area.get('output', name) != name:
                            raise ValueError('기록된 검수 이미지 경로가 다름')
                        pixels = archive.read(name)
                        if digest(pixels) != bank['hashes'][name]:
                            raise ValueError('검수 PNG 데이터의 해시가 다름')
                        original = page_image(area['sourceFile'], area['sourceSha256'])
                        l,t,r,b = area['pixelBox']
                        if not (0 <= l < r <= original.width and 0 <= t < b <= original.height):
                            raise ValueError('저장된 검수 좌표가 원본 범위를 벗어남')
                        with Image.open(io.BytesIO(pixels)) as image:
                            if image.size != (r-l,b-t) or ImageChops.difference(image.convert('RGB'), original.crop((l,t,r,b))).getbbox():
                                raise ValueError(f"검수 이미지와 현재 원본 픽셀이 다름: {area['sourceFile']}")
                trusted.append(q)
            except (KeyError, ValueError, OSError) as error:
                reasons[n] = str(error)

        if not trusted:
            return None, set(), reasons
        output.mkdir(parents=True, exist_ok=True)
        path = output/'study-bank.zip'
        numbers = {q['number'] for q in trusted}
        if len(trusted) == len(bank['questions']):
            with path.open('xb') as stream:
                stream.write(blob)
        else:
            # A reduced copy must never replace a user's previously imported bank.
            bank['id'] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{bank['id']}:{entry['sha256']}:{sorted(numbers)}"))
            bank['title'] += ' (확인된 문항)'
            bank['questions'] = trusted
            names = {name for q in trusted for field in ('images','explanations') for name in q[field]}
            bank['hashes'] = {name: bank['hashes'][name] for name in names}
            data = json.dumps(bank, ensure_ascii=False, separators=(',', ':')).encode('utf8')
            with tempfile.NamedTemporaryFile(dir=output, suffix='.tmp', delete=False) as work:
                temp = Path(work.name)
            try:
                with zipfile.ZipFile(temp, 'w', zipfile.ZIP_STORED) as new:
                    for name in sorted(names):
                        new.writestr(name, archive.read(name))
                    new.writestr('bank.json', data)
                    new.writestr('bank.sha256', digest(data))
                # Windows rename refuses an existing destination.
                os.rename(temp, path)
            finally:
                temp.unlink(missing_ok=True)
        return path, numbers, reasons
