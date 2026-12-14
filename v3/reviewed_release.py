"""Reissue previously reviewed crops after checking the selected original pages."""
from collections import Counter
from functools import lru_cache
import hashlib
import io
import json
import re
from pathlib import Path
import tempfile
import uuid
import zipfile

from PIL import Image, ImageChops

from bank import ROOT, fingerprint, publish_zip, validate_page_index
from v3.source_files import safe_path
from v3.release_checks import round_key, content


REGISTRY = Path(__file__).with_name('reviewed_bank_registry.json')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def registry_entry(exam):
    entries = {}
    for entry in read(REGISTRY)['banks']:
        key = str(entry['year']), str(entry['round'])
        if key in entries:
            raise ValueError('검수 목록에 동일 연도·회차가 중복되어 있습니다.')
        entries[key] = entry
    result = entries.get((str(exam['year']),str(exam['roundPrinted'])))
    if result and 'examDatePrinted' in result and result['examDatePrinted'] != exam.get('examDatePrinted'):
        raise ValueError('검수 목록의 인쇄 날짜가 다릅니다.')
    return result


def audit_record(q, bank, areas):
    provenance=q.get('provenance', {})
    audit=q.get('sourceReviewAudit')
    if audit is None and 'sourceReviewAudit' not in q and not provenance.get('reviewPolicy'):
        return True
    if (not isinstance(audit,dict) or audit.get('schema')!=1 or audit.get('automaticApproval') is not False
            or not isinstance(audit.get('reviewer'),str) or not audit['reviewer'].strip()
            or not re.fullmatch('[a-f0-9]{64}',str(audit.get('fingerprint')))
            or audit.get('reviewFingerprint')!=audit.get('fingerprint')
            or not all(audit.get(k) is True for k in ('sourceCompared','boundariesChecked','answerOwnershipChecked'))
            or audit.get('reviewedAnswer')!=q['answer']['ids'][0]
            or audit.get('images')!=q['images'] or audit.get('explanations')!=q['explanations']
            or type(audit.get('requiredExplanation')) is not bool):
        raise ValueError('원본 검수 근거와 현재 문항이 다릅니다.')
    if audit.get('exam') and audit['exam'] != dict(year=q['year'],round=round_key(q['round']),subject=q['subject']):
        raise ValueError('검수한 회차·과목이 다릅니다.')
    if not audit['requiredExplanation'] and not str(audit.get('explanationAbsenceEvidence') or '').strip():
        raise ValueError('원본에 해설이 없다는 검수 근거가 없습니다.')
    if any(audit['sourceHashes'].get(a['sourceFile'])!=a['sourceSha256'] for a in areas):
        raise ValueError('검수한 원본 지문이 다릅니다.')
    if any(audit['imageHashes'].get(name)!=bank['hashes'][name] for name in q['images']+q['explanations']):
        raise ValueError('검수한 이미지와 출력 이미지가 다릅니다.')
    codes={w.get('code') or 'continuation:'+','.join(w.get('reasons',['unspecified']))
           for key in ('qualityWarnings','continuationWarnings','artifactWarnings') for w in audit[key]}
    if (audit.get('answerAudit') or {}).get('acceptedValue') is None:
        codes.add('answer-not-accepted')
    if not codes.issubset(audit['warningCodes']):
        raise ValueError('검수 경고가 누락됐습니다.')
    for code in audit['warningCodes']:
        notes=[r for r in audit['resolutions'] if r.get('code')==code]
        if len(notes)!=1 or notes[0].get('outcome')!='source-verified' or not str(notes[0].get('reason') or '').strip():
            raise ValueError('미해결 검수 경고가 있습니다.')
    return audit['requiredExplanation']


def check_separation(areas, entry, page_image):
    # One immutable legacy release shares a strip of paper between two columns.
    # No coordinate tolerance is applied to other releases or to new exports.
    for a in areas:
        if a['kind']!='images':
            continue
        for b in areas:
            if b['kind']!='explanations' or a['sourceSha256']!=b['sourceSha256']:
                continue
            left,top,right,bottom=a['pixelBox']
            x,y,r,t=b['pixelBox']
            overlap=(max(x,left),max(y,top),min(r,right),min(t,bottom))
            if overlap[0]>=overlap[2] or overlap[1]>=overlap[3]:
                continue
            if (entry['sha256']=='8152610a1b4dc2c1654d58c36af55368a49a3523447a6ccb0b6f1ec1ffd11fc6'
                    and overlap==(1079,931,1094,1545)):
                im=page_image(a['sourceFile'],a['sourceSha256'])
                if sum(im.crop(overlap).convert('L').histogram()[:190])<=3:
                    continue
            raise ValueError('문제와 해설의 원본 영역이 겹칩니다.')


def issue(proj, exam, output, entry):
    """Return a new ZIP path, the source-matched numbers and per-question holds."""
    if not entry:
        return None, set(), {}
    source = Path(proj['jpgRoot']).resolve()
    output = Path(output).resolve()
    if output == source or source in output.parents:
        raise ValueError('원본 JPG 폴더 밖에 저장하세요.')
    validate_page_index(proj)
    if (str(entry.get('year',exam['year']))!=str(exam['year'])
            or str(entry.get('round',exam['roundPrinted']))!=str(exam['roundPrinted'])):
        raise ValueError('검수 자료의 회차가 다릅니다.')
    pages = {p['file']: p for p in proj['jpgPages']}
    counts = Counter(Path(name).name.casefold() for name in pages)
    unique = {Path(name).name.casefold():name for name in pages if counts[Path(name).name.casefold()]==1}
    archive_path = safe_path(ROOT, entry['file'])
    blob = archive_path.read_bytes()
    if digest(blob) != entry['sha256']:
        raise ValueError('저장된 검수 ZIP 식별값이 다릅니다.')
    reviewed = {}
    if 'coordinates' in entry:
        coords = safe_path(ROOT, entry['coordinates']).read_bytes()
        if digest(coords) != entry['coordinatesSha256']:
            raise ValueError('저장된 원본 검수 좌표가 변경됐습니다.')
        rows=json.loads(coords)
        reviewed = {q['number']: q for q in rows}
        if len(reviewed)!=len(rows) or not reviewed:
            raise ValueError('검수 좌표 목록이 비었거나 번호가 중복됩니다.')

    trusted, reasons, used = [], {}, {}
    @lru_cache(maxsize=4)
    def page_image(name, expected):
        relative = name if name in pages else unique.get(name.casefold())
        if relative is None:
            raise ValueError(f'검수 원본을 선택 폴더에서 유일하게 찾을 수 없음: {name}')
        if pages[relative]['sha256'] != expected:
            raise ValueError(f'검수 당시와 원본 해시가 다름: {name}')
        data = safe_path(source, relative).read_bytes()
        if digest(data) != expected:
            raise ValueError(f'폴더를 연 뒤 원본이 변경됨: {name}')
        with Image.open(io.BytesIO(data)) as im:
            if im.format!='JPEG':
                raise ValueError('원본 JPEG 형식이 아닙니다.')
            used[relative]=expected
            return im.convert('RGB')

    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        data = archive.read('bank.json')
        if archive.read('bank.sha256').decode().strip() != digest(data):
            raise ValueError('검수 ZIP 문항 목록의 해시가 다릅니다.')
        bank = json.loads(data)
        files=archive.namelist()
        referenced={n for q in bank['questions'] for n in q['images']+q['explanations']}
        if (len(files)!=len(set(files)) or set(files)!=referenced|{'bank.json','bank.sha256'}
                or set(bank['hashes'])!=referenced
                or any(info.compress_type!=zipfile.ZIP_STORED for info in archive.infolist())):
            raise ValueError('검수 ZIP에 누락·중복 또는 검증되지 않은 파일이 있습니다.')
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
                if (type(n) is not int or type(q['answer']['page']) is not int or q['answer']['page']<1
                        or q['status'] != 'ready' or q['reasons'] or str(q['year']) != str(exam['year'])
                        or str(q['round']) not in known_rounds or not isinstance(q['subject'],str) or not q['subject'].strip()
                        or q['answer']['kind'] != 'single' or len(q['answer']['ids']) != 1
                        or type(q['answer']['ids'][0]) is not int or q['answer']['ids'][0] not in (1,2,3,4)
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
                required=audit_record(q, bank, regions)
                check_separation(regions,entry,page_image)
                for field in ('images', 'explanations'):
                    crops = [a for a in regions if a['kind']==field]
                    if not crops and field=='explanations' and not required and not q[field]:
                        continue
                    if any('order' in a for a in crops):
                        crops=sorted(crops,key=lambda a:a['order'])
                    if (not crops or len(crops)!=len(q[field]) or
                            any(type(a.get('order',i)) is not int or a.get('order',i)!=i for i,a in enumerate(crops))):
                        raise ValueError('누락되거나 순서가 바뀐 검수 이미지')
                    page_list=[a.get('page') for a in crops]
                    source_field='sourcePages' if field=='images' else 'explanationPages'
                    if all(p is None for p in page_list):
                        page_list=q.get(source_field) or [next(i for i,p in enumerate(proj['jpgPages'],1)
                            if p['sha256']==a['sourceSha256']) for a in crops]
                    if not all(type(p) is int and p>0 for p in page_list) or sorted(page_list)!=page_list:
                        raise ValueError('검수 이미지의 쪽 순서가 올바르지 않습니다.')
                    if source_field in q and set(page_list)!=set(q[source_field]):
                        raise ValueError('검수 원본과 쪽 번호가 다릅니다.')
                    if field=='explanations' and q['answer']['page'] not in page_list:
                        raise ValueError('정답 출처가 해설 쪽에 없습니다.')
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
                            if image.format!='PNG':raise ValueError('PNG 형식 오류')
                            if image.size != (r-l,b-t) or ImageChops.difference(image.convert('RGB'), original.crop((l,t,r,b))).getbbox():
                                raise ValueError(f"검수 이미지와 현재 원본 픽셀이 다름: {area['sourceFile']}")
                            content(image)
                trusted.append(q)
            except (KeyError, ValueError, OSError, AttributeError, TypeError, StopIteration, IndexError) as error:
                reasons[n] = str(error)

        if not trusted:
            return None, set(), reasons
        output.mkdir(parents=True, exist_ok=True)
        path = output/'study-bank.zip'
        numbers = {q['number'] for q in trusted}
        with tempfile.TemporaryDirectory(dir=output,prefix='.issue-') as folder:
            temp=Path(folder)/'verified.zip'
            if len(trusted) == len(bank['questions']):
                temp.write_bytes(blob)
            else:
                # Reduced releases always have their own bank ID.
                bank['id'] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{bank['id']}:{entry['sha256']}:{sorted(numbers)}"))
                bank['title'] += ' (확인된 문항)'
                bank['questions'] = trusted
                names = {name for q in trusted for field in ('images','explanations') for name in q[field]}
                bank['hashes'] = {name: bank['hashes'][name] for name in sorted(names)}
                data = json.dumps(bank, ensure_ascii=False, separators=(',', ':')).encode('utf8')
                with zipfile.ZipFile(temp,'x',zipfile.ZIP_STORED) as new:
                    for name in sorted(names):
                        new.writestr(name, archive.read(name))
                    new.writestr('bank.json',data)
                    new.writestr('bank.sha256',digest(data))
            for relative,expected in used.items():
                if fingerprint(safe_path(source,relative))!=expected:
                    raise ValueError('재발행 중 원본이 변경됐습니다.')
            publish_zip(temp,path)
        return path, numbers, reasons
