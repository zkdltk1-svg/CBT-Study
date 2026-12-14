"""Reissue existing written sittings to temporary storage and compare registered ZIP digests."""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bank import fingerprint, jpg_project
from v3 import jpg_editor, reviewed_release


def check(source):
    start = time.monotonic()
    proj = jpg_project(source)
    matches = jpg_editor.available(proj)
    entries = reviewed_release.read(reviewed_release.REGISTRY)['banks']
    keys = {(str(v['year']), str(v['round'])) for v in entries}
    found = {(str(e['year']), str(e['roundPrinted'])) for _, e, _ in matches}
    if not keys or len(keys) != len(entries) or len(matches) != len(keys) or found != keys:
        raise ValueError('선택한 원본의 회차 목록과 검수 목록이 다릅니다.')
    print('Matched', len(matches), 'registered sittings,', len(proj['jpgPages']), 'pages', flush=True)
    total = 0
    parent = ROOT / 'private/recovery'
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='reissue-', dir=parent) as folder:
        for number, (i, exam, _) in enumerate(matches, 1):
            entry = reviewed_release.registry_entry(exam)
            archive, released, reasons = reviewed_release.issue(proj, exam, Path(folder) / str(i), entry)
            if reasons or not archive or released != set(range(1, exam['expectedQuestions'] + 1)):
                raise ValueError(f"검수 보류 · {exam['year']}년 {exam['roundPrinted']}회 · {len(reasons)}건")
            if fingerprint(archive) != entry['sha256']:
                raise ValueError('등록된 ZIP의 SHA-256과 일치하지 않습니다.')
            total += len(released)
            print(f'Checked {number}/{len(matches)} · {total} questions', flush=True)
    print('PASS all registered ZIPs identical,', total, 'questions,',
          round(time.monotonic() - start, 1), 'seconds')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('jpg_folder', type=Path)
    check(parser.parse_args().jpg_folder)
