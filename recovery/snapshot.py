"""Offline, content-addressed CBT snapshots. Uses only the Python standard library.

Do not keep the only copy on the source disk. Copy the WHOLE vault, including
packs, to move it. The browser's IndexedDB belongs to the PWA backup workflow.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import ExitStack
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import sys
import uuid
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED

HERE = Path(__file__).resolve()
CHUNK = 1024 ** 2
PACK_SIZE = 1024 * CHUNK
TEXT = {'.json', '.txt', '.jsonl', '.md', '.py', '.html', '.xml', '.csv',
        '.tsv', '.log', '.js', '.css', '.sqlite', '.sqlite3', '.db', '.ps1'}
IGNORE_DIR = {'.git', '.venv', 'venv', 'node_modules', '__pycache__',
              '.pytest_cache', '.mypy_cache', '.codex', '.agents', '.aws'}
IGNORE_FILE = {'.git', '.env', 'auth.json', 'credentials.json', 'id_rsa', 'id_ed25519',
               'thumbs.db', 'desktop.ini', 'debug.log'}
ID = re.compile(r'[a-zA-Z0-9][-a-zA-Z0-9_]{0,95}')
HASH = re.compile('[a-f0-9]{64}')


def safe_relative(value):
    if not isinstance(value, str) or not value or '\\' in value or ':' in value:
        raise ValueError('허용되지 않은 경로')
    for name in value.split('/'):
        if (name in ('', '.', '..') or name[-1] in ' .' or
                any(ord(c) < 32 or c in '<>"|?*' for c in name) or
                PureWindowsPath(name).is_reserved() or name.casefold() == '.git'):
            raise ValueError(f'안전하지 않은 경로 {value}')
    return value


def is_link(path):
    return path.is_symlink() or bool(getattr(path.lstat(), 'st_file_attributes', 0)
                                     & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def checked_file(folder, rel):
    path = folder / safe_relative(rel)
    if not path.resolve().is_relative_to(folder.resolve()) or not path.is_file() or is_link(path):
        raise ValueError(f'파일이 없거나 올바르지 않습니다. {rel}')
    return path


def inventory(root, vault):
    found = {}
    ignored = defaultdict(int)

    def abort(error):
        raise error

    for directory, dirs, names in os.walk(root, onerror=abort):
        parent = Path(directory)
        for name in sorted(dirs):
            child = parent / name
            if (name.casefold() in IGNORE_DIR or child == vault or
                    child == root / 'private/recovery'):
                ignored['runtime_or_vault_dirs'] += 1
                dirs.remove(name)
            elif is_link(child):
                raise ValueError(f'연결 디렉터리는 제외 경로로 옮겨 확인하세요. {child.relative_to(root)}')
        dirs.sort()
        for name in sorted(names):
            path = parent / name
            rel = path.relative_to(root).as_posix()
            low = name.casefold()
            if (low in IGNORE_FILE or low.startswith(('.env.', 'secrets.')) or
                    path.suffix.lower() in ('.pyc', '.key', '.pem', '.pfx', '.lnk', '.tmp', '.lock')):
                ignored['ephemeral_or_secret_files'] += 1
                continue
            if is_link(path) or not path.is_file():
                raise ValueError(f'일반 파일이 아닙니다. {rel}')
            info = path.stat()
            found[safe_relative(rel)] = (info.st_size, info.st_mtime_ns)
    return found, dict(ignored)


def transfer(src, dst=None):
    digest = sha256()
    size = 0
    while block := src.read(CHUNK):
        digest.update(block)
        size += len(block)
        if dst is not None:
            dst.write(block)
    return digest.hexdigest(), size


def file_id(path):
    with path.open('rb') as stream:
        return transfer(stream)


def validate_id(value):
    if not ID.fullmatch(value):
        raise ValueError('올바르지 않은 스냅샷 이름')
    return value


def load_manifest(vault, name):
    prefix = 'snapshots/' + validate_id(name)
    raw = checked_file(vault, prefix + '.json').read_bytes()
    expected = checked_file(vault, prefix + '.sha256').read_text('ascii').strip()
    if expected != sha256(raw).hexdigest():
        raise ValueError('백업 목록 SHA-256 불일치')
    data = json.loads(raw)
    if data.get('format') != 1 or data.get('name') != name or not data.get('files'):
        raise ValueError('지원하지 않는 백업 목록')
    seen = set()
    locations = {}
    for row in data['files']:
        rel, digest, size, pack = row
        key = safe_relative(rel).casefold()
        if key in seen or type(size) is not int or size < 0 or not HASH.fullmatch(digest):
            raise ValueError('백업 목록 중복 또는 손상')
        seen.add(key)
        if not re.fullmatch(r'[a-f0-9]{32}\.zip', pack):
            raise ValueError('백업 묶음 이름 오류')
        if locations.setdefault(digest, (size, pack)) != (size, pack):
            raise ValueError('백업 중복 경로의 내용 충돌')
    return data


def summary(data):
    return dict(snapshot=data['name'], files=len(data['files']),
                bytes=sum(row[2] for row in data['files']),
                objects=len({row[1] for row in data['files']}),
                packs=len({row[3] for row in data['files']}))


def inspect(vault, data, *, out=None, selections=()):
    by_pack = defaultdict(lambda: defaultdict(list))
    count = total = 0
    selected = set()
    for row in data['files']:
        rel, digest, size, pack = row
        if selections:
            match = [x for x in selections if rel == x or rel.startswith(x + '/')]
            if not match:
                continue
            selected.update(match)
        by_pack[pack][digest].append(row)
        total += size
        count += 1
    if set(selections) != selected:
        raise ValueError('복원 대상 경로를 찾지 못했습니다.')
    if out:
        if out.exists() or out.is_symlink() or out.resolve().is_relative_to(vault.resolve()):
            raise ValueError('백업 보관소 밖에 있는 새 폴더를 지정하세요.')
        out.parent.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(out.parent).free < total + 64 * CHUNK:
            raise OSError('복원 디스크 여유 공간이 부족합니다.')
        out.mkdir()
        marker = out / '.cbt-restore-incomplete'
        marker.write_text(data['name'], encoding='utf8')
    checked = 0
    for pack, entries in by_pack.items():
        with ZipFile(checked_file(vault, 'packs/' + pack)) as z:
            if len(set(z.namelist())) != len(z.infolist()):
                raise ValueError('손상된 묶음 파일')
            for digest, rows in entries.items():
                if z.getinfo(digest).file_size != rows[0][2]:
                    raise ValueError('백업 크기 불일치')
                if out:
                    for rel, _, size, _ in rows:
                        path = out / rel
                        if not path.resolve().is_relative_to(out.resolve()):
                            raise ValueError('복원 폴더 경계 오류')
                        path.parent.mkdir(parents=True, exist_ok=True)
                        with z.open(digest) as src, path.open('xb') as dest:
                            check = transfer(src, dest)
                        if check != (digest, size) or file_id(path) != check:
                            raise ValueError(f'복원 파일 불일치 {rel}')
                else:
                    with z.open(digest) as src:
                        if transfer(src) != (digest, rows[0][2]):
                            raise ValueError(f'백업 파일 SHA-256 불일치 {rows[0][0]}')
                checked += 1
        print(f'{"restore" if out else "verify"} {checked} objects', flush=True)
    if out:
        marker.unlink()
    return dict(files=count, bytes=total, checked_objects=checked)


def snapshot(root, vault, name, base=None, revision=None):
    if vault.is_symlink() or (vault.exists() and is_link(vault)):
        raise ValueError("연결된 백업 경로를 사용할 수 없습니다.")
    root, vault = root.resolve(), vault.resolve()
    validate_id(name)
    if root.is_relative_to(vault) or not (root / 'app/index.html').is_file():
        raise ValueError('CBT 프로젝트와 별도의 백업 폴더를 선택하세요.')
    if vault.is_relative_to(root) and not vault.is_relative_to(root / 'private/recovery'):
        raise ValueError('프로젝트 내부 백업 경로는 private/recovery 아래만 가능합니다.')
    if revision and not re.fullmatch('[a-f0-9]{7,64}', revision):
        raise ValueError('커밋 식별값 오류')
    store = vault / 'packs'
    catalog = vault / 'snapshots'
    for p in (vault, store, catalog):
        p.mkdir(parents=True, exist_ok=True)
        if is_link(p):
            raise ValueError('연결된 백업 경로를 사용할 수 없습니다.')
    target = catalog / (name + '.json')
    receipt = target.with_suffix('.sha256')
    if target.exists() or receipt.exists():
        raise FileExistsError('같은 이름의 스냅샷이 이미 있습니다.')
    index = {}
    if base:
        for _, digest, size, pack in load_manifest(vault, base)['files']:
            index[digest] = (size, pack)
    files, skipped = inventory(root, vault)
    print(f'files {len(files)}, source bytes {sum(v[0] for v in files.values())}', flush=True)
    records = []
    packed = 0
    created = []
    with ExitStack() as current:
        z = None
        for number, (rel, (size, _)) in enumerate(files.items(), 1):
            path = root / rel
            digest, actual = file_id(path)
            if actual != size:
                raise ValueError(f'작업 중 변경된 파일 {rel}')
            if digest not in index:
                if not z or z.fp.tell() + size >= PACK_SIZE:
                    current.close()
                    pack = uuid.uuid4().hex + '.zip'
                    if shutil.disk_usage(vault).free < max(size, PACK_SIZE) + 2 * 1024**3:
                        raise OSError('백업 공간 부족. 여유 공간을 확보하세요.')
                    z = current.enter_context(ZipFile(store / pack, 'x', allowZip64=True))
                    created.append(pack)
                z.compression = ZIP_DEFLATED if path.suffix.lower() in TEXT else ZIP_STORED
                with path.open('rb') as src, z.open(digest, 'w', force_zip64=size >= 2**30) as dst:
                    if transfer(src, dst) != (digest, size):
                        raise ValueError(f'백업 중 변경된 파일 {rel}')
                index[digest] = (size, pack)
                packed += size
            records.append([rel, digest, size, index[digest][1]])
            if number % 5000 == 0:
                print(f'copied {number}/{len(files)}, unique bytes {packed}', flush=True)
    if inventory(root, vault)[0] != files:
        raise ValueError('작업 중 변경이 감지돼 최종 백업을 발행하지 않았습니다.')
    data = dict(format=1, name=name, revision=revision, base=base,
                utc=datetime.now(timezone.utc).isoformat(), exclusions=skipped,
                browser='separate-export-required', files=records)
    inspect(vault, data)
    raw = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf8')
    with target.open('xb') as out:
        out.write(raw)
    with receipt.open('x', encoding='ascii') as out:
        out.write(sha256(raw).hexdigest() + '\n')
    install_reader(vault)
    result = summary(load_manifest(vault, name))
    result.update(new_packs=len(created), new_bytes=sum((store / p).stat().st_size for p in created),
                  exclusions=skipped, manifest_sha256=sha256(raw).hexdigest())
    return result


def install_reader(vault):
    """Provide a standalone reader next to the packs, never overwrite user files."""
    for name in ('snapshot.py', 'manager.py', 'Restore-CBT.cmd', 'README.md'):
        source = HERE.with_name(name)
        target = vault / name
        if source.is_file() and not target.exists():
            with target.open('xb') as dst:
                dst.write(source.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['create', 'list', 'verify', 'restore', 'compare'])
    parser.add_argument('--root', type=Path, default=HERE.parents[1])
    parser.add_argument('--vault', type=Path)
    parser.add_argument('--name')
    parser.add_argument('--base', help='previous snapshot, to reuse file data')
    parser.add_argument('--revision')
    parser.add_argument('--out', type=Path)
    parser.add_argument('--only', action='append', default=[], help='exact file or directory')
    args = parser.parse_args()
    root = args.root.resolve()
    vault = args.vault or (HERE.parent if (HERE.parent / 'snapshots').is_dir()
                           else root / 'private/recovery/vault')
    if not vault.is_absolute():
        vault = vault.absolute()
    if args.action == 'list':
        for path in sorted((vault / 'snapshots').glob('*.sha256')):
            print(json.dumps(summary(load_manifest(vault, path.stem)), ensure_ascii=False))
        return 0
    if args.action == 'create':
        name = args.name or datetime.now().strftime('cbt-%Y%m%d-%H%M%S')
        result = snapshot(root, vault, name, args.base, args.revision)
    else:
        if not args.name:
            parser.error('--name required')
        data = load_manifest(vault, args.name)
        if args.action == 'compare':
            expected = {p: (h, n) for p, h, n, _ in data['files']}
            current, _ = inventory(root, vault)
            changed = [p for p, info in expected.items() if p not in current or file_id(root / p) != info]
            extra = sorted(set(current) - expected.keys())
            result = dict(different=len(changed), extra=len(extra), examples=(changed + extra)[:5])
            print(json.dumps(result, ensure_ascii=False))
            return int(bool(changed or extra))
        if args.action == 'restore' and not args.out:
            parser.error('--out required')
        result = inspect(vault, data, out=args.out if args.action == 'restore' else None,
                         selections=[safe_relative(x) for x in args.only])
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, BadZipFile) as exc:
        print(f'중단 · {exc}', file=sys.stderr)
        sys.exit(1)
