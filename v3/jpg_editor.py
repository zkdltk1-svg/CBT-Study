"""Bridge the saved book observations into the JPG review editor."""
import json
from pathlib import Path

from bank import ROOT, fingerprint, question, save_json, sha, validate_page_index
import io
from v3.source_files import resolve_source, refresh_sources, safe_path

WARNING_LABELS = {
    'answer-candidate-missing': '인쇄 정답 후보를 찾지 못함',
    'answer-glyph-low-confidence': '인쇄 정답 숫자가 불분명함',
    'answer-glyph-disagreement': '정답 판독 결과가 서로 다름',
    'answer-ownership-unresolved': '인쇄 정답이 어느 문항에 속하는지 확인 불가',
    'printed-answer-in-question-image': '문제 이미지에 인쇄 정답이 섞임',
    'solution-image-not-generated': '해설 이미지 없음',
    'question-image-not-generated': '문제 이미지 없음',
    'sparse-or-edge-only-image': '이미지 대부분이 여백이거나 인쇄 내용이 잘림',
    'blank-image': '비어 있는 이미지',
}


def available(proj):
    work = ROOT/'private/v3'
    catalog = work/'v43-book-catalog.json'
    scan = work/'v43-book-candidates'
    markers = work/'marker-training-v3'
    if not all(p.is_file() for p in (catalog, scan/'scan.json', markers/'manifest.json')):
        return []
    selected = Path(proj['jpgRoot']).resolve()
    validate_page_index(proj)
    pages = {safe_path(selected,p['file']):p['sha256'] for p in proj['jpgPages']}
    verified = {}

    def matches_file(path, expected):
        if not expected or not path.is_file():
            return False
        if path not in verified:
            verified[path] = fingerprint(path)
        return verified[path] == expected
    refresh_sources()
    templates = [t for t in json.loads((markers/'manifest.json').read_text(encoding='utf8'))['templates']
                 if t['file'].startswith(('answer-', 'choice-'))]
    matches = []
    for index, exam in enumerate(json.loads(catalog.read_text(encoding='utf8'))['exams'], 1):
        record = json.loads((scan/'pages'/f"{exam['startIndex']:05}.json").read_text(encoding='utf8'))
        for root in (selected, selected.parent):
            try:
                path = resolve_source(root, record['source'])
                if pages.get(path) != record['sourceSha256']:
                    continue
                if not matches_file(path, record['sourceSha256']):
                    continue
                for template in templates:
                    original = resolve_source(root, template['sourceFile'])
                    evidence = template.get('sourceSha256') or pages.get(original)
                    if not matches_file(original, evidence):
                        raise ValueError('마커 원본이 변경됐거나 누락됐습니다.')
                    if template.get('sha256') and not matches_file(safe_path(markers,template['file']),template['sha256']):
                        raise ValueError('마커 이미지가 변경됐습니다.')
            except ValueError:
                continue
            matches.append((index, exam, root))
            break
    return matches


def analyze(proj, selection, output, certificate):
    from v3.book_pipeline import run
    index, _, source = selection
    work = ROOT/'private/v3'
    policy = work/'source-folders-20261128/source-policy.json'
    run(source, work/'marker-training-v3', work/'v43-book-candidates', work/'v43-book-catalog.json',
        output, start=index, count=1, source_policy=policy if policy.is_file() else None)
    manifest, = output.glob('*/candidate-bank/manifest.json')
    return import_candidates(proj, source, json.loads(manifest.read_text(encoding='utf8')), certificate)


def study_workflow(proj, selection, output, certificate):
    from v3.reviewed_release import issue, registry_entry
    _, exam, _ = selection
    expected = set(range(1, exam['expectedQuestions']+1))
    rejection = None
    try:
        archive, issued, failed = issue(proj, exam, output, registry_entry(exam))
    except (ValueError, OSError) as error:
        archive, issued, failed = None, set(), {}
        rejection = str(error)
    pending = expected - issued
    candidates = []
    analysis_error = None
    if pending:
        try:
            candidates = [q for q in analyze(proj, selection, output/'analysis', certificate)
                          if q['number'] in pending]
        except (ValueError, OSError, ImportError) as error:
            analysis_error = str(error)
    by_number = {q['number']:q for q in candidates}
    holds = []
    for number in sorted(pending):
        q = by_number.get(number)
        page = q['page'] if q else None
        reasons = [failed.get(number) or rejection or '원문 대조를 완료한 근거 없음']
        if q:
            reasons += q['reasons'][1:]
        else:
            reasons += [analysis_error or '번호 또는 문제 영역 후보 없음']
        holds.append(dict(number=number, page=page, source=proj['jpgPages'][page-1]['file'] if page else None,
                          reasons=reasons, questionRegions=q['areas'] if q else [], answer=q['answer'] if q else None))
    output.mkdir(parents=True, exist_ok=True)
    report = dict(year=exam['year'], round=exam['roundPrinted'], expected=len(expected),
                  released=sorted(issued), reusedReview=len(issued), newlyApproved=0,
                  zip=archive.name if archive else None, held=holds)
    save_json(output/'review-summary.json', report)
    lines = [f"{report['year']}년 제{report['round']}회 · 학습용 {len(issued)}문항 · 보류 {len(holds)}문항",
             f"학습용 파일: {report['zip'] or '없음'}", '']
    for hold in holds:
        location = hold['source'] or '원본 위치 미확정'
        readable = ' / '.join(WARNING_LABELS.get(code, code) for code in hold['reasons'])
        lines.append(f"{hold['number']}번 · {location} · {readable}")
    (output/'review-summary.txt').write_text('\n'.join(lines)+'\n', encoding='utf-8-sig')
    return dict(candidates=candidates, output=output, report=report)


def import_candidates(proj, source, manifest, certificate):
    from PIL import Image
    from v3.release_checks import checked_pixels
    from review_workflow import item_id
    refresh_sources()
    validate_page_index(proj)
    selected = Path(proj['jpgRoot']).resolve()
    page_map = {safe_path(selected, p['file']): i for i, p in enumerate(proj['jpgPages'], 1)}
    sizes = {}

    def area(entry):
        path = resolve_source(source, entry['source'])
        n = page_map[path]
        if proj['jpgPages'][n-1]['sha256'] != entry['sourceSha256']:
            raise ValueError(f'후보 원본과 현재 JPG가 다릅니다: {path.name}')
        if n not in sizes:
            data=path.read_bytes()
            if sha(data)!=entry['sourceSha256']:
                raise ValueError(f'후보 생성 이후 원본 JPG가 변경됐습니다. {path.name}')
            with Image.open(io.BytesIO(data)) as im:
                if im.format!='JPEG':
                    raise ValueError('원본 JPG 형식이 올바르지 않습니다.')
                sizes[n] = im.size
        pixels=checked_pixels(dict(originalPixelBox=entry['pixelBox']),sizes[n])
        return [n, [v/sizes[n][i%2] for i,v in enumerate(pixels)]]

    imported = []
    for candidate in manifest['questions']:
        try:
            n = page_map[resolve_source(source, candidate['sourceFile'])]
            questions = [area(a) for a in candidate['questionImages']]
            solutions = [area(a) for a in candidate['solutionImages']]
        except KeyError as exc:
            raise ValueError('회차 원본이 선택한 폴더에 모두 들어 있어야 합니다. 상위 폴더를 선택해 다시 시도하세요.') from exc
        meta = dict(certificate=certificate, year=str(candidate['year']), round=str(candidate['round']), subject='')
        q = question(candidate['number'], [n, []], meta)
        q.update(areas=questions, solutions=solutions, status='review',
                 reasons=['JPG 자동 추출 · 과목·문제·해설·인쇄 정답을 원본과 대조하세요.'],
                 date=candidate['date'])
        for field in ('qualityWarnings', 'artifactWarnings', 'continuationWarnings'):
            for warning in candidate.get(field, []):
                q['reasons'].append(warning.get('code') or ', '.join(warning.get('reasons', [])))
        value = candidate.get('answerCandidate')
        answers = candidate.get('answerRegion', [])
        if type(value) is int and value in (1, 2, 3, 4) and len(answers) == 1:
            answer_page = page_map.get(resolve_source(source, answers[0]['source']))
            if answer_page in {p for p,_ in solutions}:
                q['answer'] = dict(kind='single', ids=[value], page=answer_page)
        q['id'] = item_id(proj, q)
        imported.append(q)
    return imported
