import json
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from zipfile import BadZipFile

from recovery.snapshot import inspect, load_manifest, safe_relative, snapshot


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.src = self.root / 'study'
        self.vault = self.src / 'private/recovery/vault'
        for name in ('app/index.html', 'private/input/예제.jpg', 'private/work/예제.jpg',
                     'private/delivery/a.zip', '.venv/skipped', '.env', '.git/config'):
            p = self.src / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b'123' if name.endswith('jpg') else name.encode())
        self.result = snapshot(self.src, self.vault, 'first')

    def test_backup_restore_no_overwrites(self):
        self.assertEqual((self.result['files'], self.result['objects']), (4, 3))
        data = load_manifest(self.vault, 'first')
        out = self.root / 'restore'
        self.assertEqual(inspect(self.vault, data, out=out)['files'], 4)
        for rel, *_ in data['files']:
            self.assertEqual((self.src / rel).read_bytes(), (out / rel).read_bytes())
        self.assertFalse((out / '.cbt-restore-incomplete').exists())
        self.assertRaises(ValueError, inspect, self.vault, data, out=out)
        self.assertRaises(ValueError, inspect, self.vault, data, out=self.src)
        self.assertRaises(FileExistsError, snapshot, self.src, self.vault, 'first')

    def test_linked_worktree_pointer_is_never_copied(self):
        tree = self.root / 'linked-study'
        (tree / 'app').mkdir(parents=True)
        (tree / 'app/index.html').write_text('CBT', encoding='utf8')
        (tree / '.git').write_text('gitdir: ../gitdata/worktrees/study', encoding='utf8')
        result = snapshot(tree, self.vault, 'linked')
        self.assertEqual(result['files'], 1)
        data = load_manifest(self.vault, 'linked')
        self.assertEqual([row[0] for row in data['files']], ['app/index.html'])
        self.assertRaises(ValueError, safe_relative, '.git')

    def test_incremental_and_selective(self):
        self.assertEqual(snapshot(self.src, self.vault, 'next', 'first')['new_bytes'], 0)
        (self.src / 'app/index.html').write_text('v2', encoding='utf8')
        self.assertEqual(snapshot(self.src, self.vault, 'new', 'first')['new_packs'], 1)
        for name, body in [('first', 'app/index.html'), ('new', 'v2')]:
            out = self.root / name
            inspect(self.vault, load_manifest(self.vault, name), out=out, selections=['app'])
            self.assertEqual((out / 'app/index.html').read_text(encoding='utf8'), body)
            self.assertFalse((out / 'private').exists())

    def test_corrupt_or_unsafe(self):
        data = load_manifest(self.vault, 'first')
        (self.vault / 'packs' / data['files'][0][-1]).write_bytes(b'broken fixture')
        self.assertRaises(BadZipFile, inspect, self.vault, data)
        for path in ('../x', 'c:/abs', '/root', 'x\\y', 'nul', '.git/config', 'x:stream', 'x./y'):
            self.assertRaises(ValueError, safe_relative, path)
        data['files'][0][0] = '../x'
        raw = json.dumps(data).encode()
        prefix = self.vault / 'snapshots/first.json'
        prefix.write_bytes(raw)
        self.assertRaises(ValueError, load_manifest, self.vault, 'first')
        prefix.with_suffix('.sha256').write_text(sha256(raw).hexdigest(), encoding='ascii')
        self.assertRaises(ValueError, load_manifest, self.vault, 'first')
