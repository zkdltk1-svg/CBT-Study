"""Exercise the Tk batch workflow with temporary data and noninteractive dialogs."""
import json
from pathlib import Path
import tempfile
import time
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import patch

import bank
import converter
from review_ui import STATES
from test_v7_review import fixture
from v2.quality import validate_book


def children(widget):
    for child in widget.winfo_children():
        yield child
        yield from children(child)


class EditorReview(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch('converter.ROOT', self.folder))
        self.obj = fixture(self.folder)
        self.path = self.folder / 'checkpoint.json'
        bank.save_json(self.path, self.obj)
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        root.withdraw()
        self.root = root
        self.addCleanup(root.destroy)
        self.editor = converter.Editor(root)
        self.addCleanup(lambda: self.editor.doc.close() if self.editor.doc else None)
        self.error = self.enterContext(patch('converter.mb.showerror'))
        self.info = self.enterContext(patch('converter.mb.showinfo'))
        self.enterContext(patch('converter.mb.askyesno', return_value=True))
        self.editor.accept_document(self.obj, self.path)
        root.update()

    def settle(self):
        stop = time.monotonic() + 20
        while self.editor.running and time.monotonic() < stop:
            self.root.update()
            time.sleep(.02)
        self.root.update()
        self.assertFalse(self.editor.running)
        self.assertFalse(self.error.called, self.error.call_args)

    def test_inspection_filter_and_jump_to_pending(self):
        self.editor.only.set(True)
        self.editor.refresh()
        panel = self.editor.open_review()
        self.assertEqual(panel.tree.get_children(), ('2',))
        panel.state.set(STATES[2])
        panel.search.set('2025 2회')
        panel.select_all()
        self.assertEqual(panel.selected(), [2])
        panel.open_row()
        self.assertEqual(self.editor.idx, 2)
        self.assertEqual(self.editor.pg.get(), 3)
        self.editor.vars['subject'].set('미저장')
        with self.assertRaises(ValueError):
            self.editor.open_review()

    def test_hand_edit_invalidated_and_persisted_from_modal(self):
        panel = self.editor.open_review()
        panel.state.set(STATES[1])
        panel.tree.selection_set('0', '1')
        panel.edit()
        dialog, = [w for w in panel.win.winfo_children() if isinstance(w, tk.Toplevel)]
        entries = [w for w in children(dialog) if type(w) is ttk.Entry]
        entries[-1].insert(0, '새 과목')
        button, = [w for w in children(dialog) if type(w) is ttk.Button]
        button.invoke()
        self.root.update()
        self.assertFalse(self.error.called, self.error.call_args)
        saved = json.loads(self.path.read_text(encoding='utf8'))
        self.assertEqual(panel.report['held'], 3)
        for q in saved['questions'][:2]:
            self.assertEqual(q['subject'], '새 과목')
            self.assertNotIn('manualReview', q)
            self.assertFalse(q['provenance']['answerVerified'])
        self.assertEqual(saved['questions'][3]['status'], 'ready')
        panel.close()

    def test_export_dialog_and_target_recheck(self):
        panel = self.editor.open_review()
        panel.state.set(STATES[2])
        panel.tree.selection_set('0', '1', '2')
        panel.edition()
        dialog, = [w for w in panel.win.winfo_children() if isinstance(w, tk.Toplevel)]
        button, = [w for w in children(dialog) if type(w) is ttk.Button]
        with patch('review_ui.fd.askdirectory', return_value=str(self.folder)):
            button.invoke()
        self.settle()
        path, = self.folder.glob('CBT-*/release.json')
        result = json.loads(path.read_text(encoding='utf8'))
        self.assertEqual((result['released'], result['held'], result['omitted']), (2, 1, 1))
        self.assertEqual(result['files'][0]['scope'], 'sitting')
        self.assertTrue(self.info.called)
        panel.close()

    def test_edited_answer_cannot_retain_approval_or_undo_other_items(self):
        self.editor.show_item(0)
        path = self.folder / 'answers.csv'
        path.write_text('certificate,year,round,subject,number,kind,ids,page\n'
                        '연습,2025,1,합성 과목,1,single,2,1\n', encoding='utf8')
        with patch('converter.fd.askopenfilename', return_value=str(path)):
            self.editor.answers()
        item = self.editor.selected()
        self.assertEqual(item['status'], 'review')
        self.assertNotIn('manualReview', item)
        self.assertFalse(item['provenance']['boundaryVerified'])
        self.assertEqual(self.editor.vars['answer'].get(), '2')
        self.assertEqual(self.editor.proj['questions'][1]['status'], 'ready')

    def test_unsaved_checkpoint_does_not_replace_editor(self):
        original = self.path.read_bytes()
        planned = converter.review.with_metadata(self.obj, [0], {'subject': '변경'})[0]
        with patch('converter.save_json', side_effect=PermissionError), self.assertRaises(PermissionError):
            self.editor.commit_project(planned)
        self.assertIs(self.editor.proj, self.obj)
        self.assertEqual(self.path.read_bytes(), original)

    def test_repeat_and_scan_cache_reuse(self):
        self.obj['questions'] = self.obj['questions'][:1]
        self.editor.refresh()
        self.editor.show_item(0)
        self.editor.first.set(1)
        self.editor.last.set(3)
        self.editor.repeat()
        self.assertEqual(len(self.editor.proj['questions']), 3)
        self.assertEqual(self.editor.proj['questions'][1]['status'], 'review')
        self.assertNotIn('manualReview', self.editor.proj['questions'][1])
        with patch('bank.detect', return_value=[]) as detect:
            for _ in range(2):
                self.editor.first.set(2)
                self.editor.last.set(3)
                self.editor.scan()
                self.settle()
            self.assertEqual(detect.call_count, 2)
            self.assertEqual(self.editor.proj['unrecognizedPages'], [2, 3])
            self.editor.first.set(2)
            self.editor.scan(fresh=True)
            self.settle()
            self.assertEqual(detect.call_count, 4)

    def test_crop_preview_compares_full_source_and_cut(self):
        self.editor.show_item(0)
        win = self.editor.preview()
        self.root.update()
        self.assertEqual(len(win.images), 4)
        picker, = [w for w in children(win) if isinstance(w, ttk.Combobox)]
        picker.current(1)
        picker.event_generate('<<ComboboxSelected>>')
        self.root.update()
        self.assertEqual(win.images[1].width(), 300)
        self.assertFalse(self.error.called)
        win.destroy()

    def test_csv_invalid_approval_cannot_replace_good_rows(self):
        self.editor.show_item(0)
        path = self.folder / 'answers.csv'
        before = self.path.read_bytes()
        path.write_text('certificate,year,round,subject,number,kind,ids,page\n'
                        '연습,2025,1,합성 과목,1,single,2,1\n'
                        '연습,2025,1회,합성 과목,3,single,22,2\n', encoding='utf8')
        with patch('converter.fd.askopenfilename', return_value=str(path)), self.assertRaises(ValueError):
            self.editor.answers()
        self.assertEqual(before, self.path.read_bytes())
        self.assertTrue(bank.manual_review_matches(self.obj, self.obj['questions'][0]))

    def test_v2_reevaluation_respects_only_current_manual_decisions(self):
        items = self.obj['questions']
        items[1]['answer']['ids'] = [4]
        summary = validate_book(items, project=self.obj)
        self.assertEqual(summary['approved'], 2)
        self.assertTrue(items[0]['validation']['manualReviewRetained'])
        self.assertEqual(items[1]['status'], 'review')
        self.assertEqual(items[2]['status'], 'review')
