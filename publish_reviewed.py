"""Issue verified format-1 collections from a saved converter project, entirely offline."""
import argparse
from collections import defaultdict
from contextlib import closing
import json
import os
from pathlib import Path
import re
import tempfile
import uuid
import zipfile

import bank
from recovery.banks import audit_delivery, BANK_LIMIT, positive_int, unique_object
from review_workflow import assess, item_key
from v2.store import digest

SCOPES = {'sitting': (4, '회차별'), 'year': (3, '연도별'), 'book': (2, '전권')}
PUBLIC_FIELDS = ('id', 'rev', 'number', 'certificate', 'year', 'round', 'subject', 'page',
                 'bookPage', 'text', 'options', 'answer', 'type', 'status', 'reasons',
                 'tags', 'subquestions', 'points', 'date', 'manualReview')


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def read_project(path):
    obj = json.loads(Path(path).read_text(encoding='utf-8-sig'), object_pairs_hook=unique_object)
    if (obj.get('format') != 1 or not isinstance(obj.get('questions'), list)
            or not positive_int(obj.get('version')) or not obj.get('id') or not obj.get('pdfId')):
        raise ValueError('변환기에서 저장한 작업을 선택하세요.')
    return obj


def save_report(proj, path):
    """New files only. A report can never replace a checkpoint or an image."""
    path = Path(path)
    if path.suffix.lower() != '.json':
        raise ValueError('새 JSON 파일 이름을 입력하세요.')
    report = assess(proj)
    with path.open('x', encoding='utf8') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
    return report


def render(proj, selected, folder, progress):
    """Write each unique approved image once to a private temporary spool."""
    rendered, assets = {}, {}

    def write(name, data):
        checksum = bank.sha(data)
        path = folder / checksum
        if not path.exists():
            path.write_bytes(data)
        assets[name] = (checksum, len(data))

    with bank.open_document(proj) as doc, closing(bank.CropWriter(
            doc, proj.get('sourceType') == 'jpg')) as writer:
        for i, src in enumerate(selected, 1):
            q = {k: src[k] for k in PUBLIC_FIELDS if k in src}
            q['permanentId'] = src.get('permanentId') or q['id']
            writer.render(src, q, write)
            rendered[src['id']] = q
            progress('원본 이미지 확인', i, len(selected))
    return rendered, assets


def images(q):
    return q['images'] + q['explanations']


def split_parts(questions, assets, limit):
    """Keep a margin for ZIP headers, metadata and the browser's entry count limit."""
    chunk, size, count = [], 0, 0
    for q in questions:
        paths = images(q)
        cost = len(encode(q)) + 1 + sum(assets[n][1] + 160 + 3 * len(n) for n in paths)
        if chunk and (size + cost + 2048 > limit or count + len(paths) > 65000):
            yield chunk
            chunk, size, count = [], 0, 0
        chunk.append(q)
        size += cost
        count += len(paths)
    if chunk:
        yield chunk


def write_part(proj, out, spool, assets, scope, key, part, position, count, sequence, limit):
    ids = [q['id'] for q in part]
    identity = digest([proj['id'], scope, list(key), ids])
    # Different subsets may be issued independently from a read-only checkpoint.
    version = proj['version'] + sum(q['rev'] for q in part)
    if not positive_int(version):
        raise ValueError('문제은행 버전이 범위를 벗어났습니다.')
    label = ' · '.join(key) + ' · ' + SCOPES[scope][1]
    if count > 1:
        label += f' · {position}/{count}'
    hashes = {name: assets[name][0] for q in part for name in images(q)}
    metadata = dict(format=1, id=str(uuid.uuid5(uuid.NAMESPACE_URL, 'cbt:edition:' + identity)),
                    title=label, certificate=key[0], track=key[1], version=version,
                    pdfId=proj['pdfId'], questions=part, hashes=hashes)
    filename = re.sub(r'[^\w·-]+', '-', '-'.join(key)).strip('-')[:62]
    path = out / f'{sequence:03d}-{filename}-{scope}-{position:02d}.zip'
    data = encode(metadata)
    with zipfile.ZipFile(path, 'x', zipfile.ZIP_STORED, allowZip64=False) as archive:
        for name, checksum in hashes.items():
            archive.writestr(name, (spool / checksum).read_bytes())
        archive.writestr('bank.json', data)
        archive.writestr('bank.sha256', bank.sha(data))
    size = path.stat().st_size
    if size > limit:
        raise ValueError(f"{part[0]['number']}번이 포함된 ZIP이 크기 제한을 넘었습니다. 원문 영역을 확인하세요.")
    return dict(file=path.name, scope=scope, title=label, id=metadata['id'], version=version,
                questions=len(part), bytes=size, sha256=bank.fingerprint(path))


def publish(proj, target, scopes=('sitting',), *, indices=None, progress=None, limit=BANK_LIMIT):
    if not scopes or any(scope not in SCOPES for scope in scopes) or not 0 < limit <= BANK_LIMIT:
        raise ValueError('발행 단위와 용량을 확인하세요.')
    if not positive_int(proj['version']):
        raise ValueError('작업 버전을 확인하세요.')
    progress = progress or (lambda *_: None)
    target = Path(target).absolute()
    if target.exists() or target.is_symlink():
        raise FileExistsError('기존 결과는 보존됩니다. 새 폴더 이름을 지정하세요.')
    if proj.get('sourceType') == 'jpg' and Path(proj['jpgRoot']).resolve() in target.resolve().parents:
        raise ValueError('원본 JPG 폴더 밖에 저장하세요.')
    report = assess(proj)
    all_indices = set(range(report['total']))
    chosen = all_indices if indices is None else set(indices)
    if not chosen <= all_indices or any(type(i) is not int for i in chosen):
        raise ValueError('선택한 문항 범위를 확인하세요.')
    selected = [proj['questions'][i] for i in sorted(chosen) if report['rows'][i]['eligible']]
    if not selected:
        raise ValueError('검수자와 원문 대조가 확인된 발행 가능 문항이 없습니다.')
    progress('원본 확인', 0, 1)
    bank.verify_project(proj)
    selected.sort(key=lambda q: (item_key(q)[:4], q['page'], int(q['number']), q['id']))
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.cbt-release-', dir=target.parent) as work:
        out = Path(work) / 'verified'
        out.mkdir()
        rendered, assets = render(proj, selected, Path(work), progress)
        groups = defaultdict(list)
        for scope in dict.fromkeys(scopes):
            for src in selected:
                key = item_key(src)[:SCOPES[scope][0]]
                groups[scope, key].append(rendered[src['id']])
        entries = []
        for group, ((scope, key), items) in enumerate(groups.items(), 1):
            parts = list(split_parts(items, assets, limit))
            for i, part in enumerate(parts, 1):
                entry = write_part(proj, out, Path(work), assets, scope, key, part, i,
                                   len(parts), len(entries) + 1, limit)
                entries.append(entry)
            progress('검수본 ZIP 작성', group, len(groups))
        progress('ZIP과 문항 대응 검사', 0, 1)
        check = audit_delivery(out)
        summary = check['summary']
        if (summary['failures'] or summary['holds'] or summary['documents'] != len(entries)
                or summary['question_rows'] != len(selected) * len(set(scopes))):
            raise ValueError('출력 ZIP 재검사에 실패했습니다. 문항·이미지·정답 정보를 확인하세요.')
        manifest = dict(schema=1, sourceSha256=proj['pdfId'], automaticApproval=False,
                        coverageVerified=False, selected=len(chosen), released=len(selected),
                        held=len(chosen) - len(selected), omitted=len(all_indices - chosen),
                        files=entries, verification=summary)
        bank.save_json(out / 'release.json', manifest)
        bank.save_json(out / 'review.json', report)
        progress('발행 전 원본 재확인', 0, 1)
        bank.verify_project(proj)
        progress('발행 전 원본 재확인', 1, 1)
        if target.exists() or target.is_symlink():
            raise FileExistsError('저장할 폴더가 이미 있습니다.')
        os.rename(out, target)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest='action', required=True)
    for action in ('report', 'publish'):
        command = subparsers.add_parser(action)
        command.add_argument('project', type=Path)
        command.add_argument('output', type=Path)
    command.add_argument('--scope', choices=SCOPES, action='append')
    command.add_argument('--year', help='연도 네 자리')
    command.add_argument('--round', help='회차 번호 또는 통합 회차')
    command.add_argument('--subject', help='과목명')
    args = parser.parse_args(argv)
    try:
        proj = read_project(args.project)
        if args.action == 'report':
            result = save_report(proj, args.output)
            summary = {k: result[k] for k in ('total', 'eligible', 'held')}
        else:
            from recovery.banks import normalize_round, label
            indices = [i for i, q in enumerate(proj['questions'])
                       if (not args.year or label(q['year']).removesuffix('년').strip() == args.year)
                       and (not args.round or normalize_round(q['round']) == normalize_round(args.round))
                       and (not args.subject or label(q['subject']) == label(args.subject))]
            result = publish(proj, args.output, args.scope or ['sitting'], indices=indices)
            summary = {k: result[k] for k in ('selected', 'released', 'held', 'omitted', 'verification')}
        print(json.dumps(summary, ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
