"""Use the project and standalone Tk tools against a temporary Korean path."""
from pathlib import Path
import runpy
import shutil
import sys
import tempfile
import time
import tkinter as tk
from tkinter import filedialog, messagebox
import unittest
from unittest.mock import patch

from recovery import snapshot


class RecoveryWindow(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.project = self.folder / '임시 프로젝트'
        self.vault = self.project / 'private/recovery/vault'
        self.target = self.folder / '복원 위치'
        self.target.mkdir()
        tool = self.project / 'recovery'
        tool.mkdir(parents=True)
        for filename in ('manager.py', 'snapshot.py', 'Restore-CBT.cmd', 'README.md'):
            shutil.copyfile(snapshot.HERE.with_name(filename), tool / filename)
        for rel in ('app/index.html', 'serve.py', 'Start-CBT.cmd',
                    'private/delivery/예제.zip', 'private/input/교재.jpg', '.git'):
            path = self.project / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(rel.encode('utf8'))
        self.enterContext(patch.object(filedialog, 'askdirectory', return_value=str(self.target)))
        self.enterContext(patch.object(messagebox, 'askokcancel', return_value=True))
        self.info = self.enterContext(patch.object(messagebox, 'showinfo'))

    def window(self, folder):
        # Load the same script as the launchers without opening a visible main loop.
        with patch.dict(sys.modules, {'snapshot': snapshot}):
            tool = runpy.run_path(str(folder / 'manager.py'))
        win = tk.Toplevel(self.root)
        win.withdraw()
        return tool['Recovery'](win)

    def invoke(self, ui, label):
        action, = [b for b in ui.actions if b.cget('text') == label]
        action.invoke()
        self.assertTrue(ui.busy)
        self.assertTrue(all(b.instate(['disabled']) for b in ui.actions))
        limit = time.monotonic() + 30
        while ui.busy and time.monotonic() < limit:
            self.root.update()
            time.sleep(0.01)
        self.assertFalse(ui.busy)
        self.assertTrue(all(b.instate(['!disabled']) for b in ui.actions))
        lines = ui.log.get('1.0', 'end').strip().splitlines()
        self.assertEqual(lines[-1], '검증 완료', lines)

    def test_create_verify_and_restore_from_both_tools(self):
        ui = self.window(self.project / 'recovery')
        self.assertEqual(Path(ui.vault.get()), self.vault)
        self.invoke(ui, '새 백업 만들기')
        self.assertEqual(len(ui.table.selection()), 1)
        self.invoke(ui, '선택 백업 검증')
        self.invoke(ui, '앱과 문제은행 복원')
        output, = self.target.iterdir()
        self.assertEqual((output / 'private/delivery/예제.zip').read_bytes(),
                         'private/delivery/예제.zip'.encode('utf8'))
        self.assertFalse((output / 'private/input').exists())
        self.assertFalse((output / '.cbt-restore-incomplete').exists())

        portable = self.window(self.vault)
        self.assertTrue(portable.portable)
        self.assertNotIn('새 백업 만들기', [b.cget('text') for b in portable.actions])
        self.assertEqual(portable.table.selection(), ui.table.selection())
        second = self.folder / '다른 복원 위치'
        second.mkdir()
        with patch.object(filedialog, 'askdirectory', return_value=str(second)):
            self.invoke(portable, '전체 복원')
        restored, = second.iterdir()
        self.assertEqual((restored / 'private/input/교재.jpg').read_bytes(),
                         'private/input/교재.jpg'.encode('utf8'))
        self.assertTrue((restored / 'app/index.html').is_file())
        self.assertFalse((restored / '.git').exists())
        self.assertFalse((restored / '.cbt-restore-incomplete').exists())
        self.info.assert_not_called()
