"""Withdrawn Tk editor against generated source files. No real dialogs or user profiles."""
import json
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw
import bank
import converter


class EditorResume(unittest.TestCase):
    def setUp(self):
        self.folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch('converter.ROOT',self.folder))
        self.source=self.folder/'input'
        self.source.mkdir()
        image=Image.new('RGB',(640,820),'white')
        draw=ImageDraw.Draw(image)
        for y in (50,510):
            draw.rectangle((80,y,420,y+130),fill='black')
        image.save(self.source/'1.jpg')
        image.save(self.source/'2.jpg')
        self.project=bank.jpg_project(self.source)
        self.project['cursor']=2
        meta=dict(certificate='TEST',year='2026',subject='Fixture',round='1회')
        q=bank.question(1,[1,[0,0,1,.48]],meta)
        q.update(solutions=[[1,[0,.5,1,1]]],answer=dict(kind='single',ids=[1],page=1))
        self.project['questions']=[q]
        self.path=self.folder/'project.json'
        bank.save_json(self.path,self.project)
        try:
            self.root=tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.editor=converter.Editor(self.root)
        self.errors=self.enterContext(patch('converter.mb.showerror'))
        self.enterContext(patch('converter.fd.askopenfilename',return_value=str(self.path)))
        self.enterContext(patch('converter.sd.askstring',return_value='fixture'))

    def resume(self):
        self.editor.resume()
        stop=time.monotonic()+10
        while self.editor.running and time.monotonic()<stop:
            self.root.update()
            time.sleep(.02)
        self.assertFalse(self.editor.running)

    def test_non_cursor_page_damage_cannot_overwrite_work(self):
        sentinel=self.path.read_bytes()
        (self.source/'1.jpg').write_bytes(b'changed')
        self.resume()
        self.assertTrue(self.errors.called)
        self.assertIsNone(self.editor.proj)
        self.assertEqual(self.path.read_bytes(),sentinel)

    def test_resume_explicit_review_and_snapshot_record(self):
        self.resume()
        self.assertFalse(self.errors.called,self.errors.call_args)
        editor=self.editor
        self.assertEqual(editor.pg.get(),2)
        editor.list.selection_set(0)
        editor.select()
        editor.update(True)
        saved=json.loads(self.path.read_text(encoding='utf8'))
        q=saved['questions'][0]
        self.assertEqual(q['status'],'ready')
        self.assertEqual(q['manualReview']['fingerprint'],bank.review_fingerprint(saved,q))
        self.assertFalse(q['manualReview']['automaticApproval'])
        bank.export(saved,self.folder/'ready.zip')
        editor.vars['subject'].set('Updated')
        editor.update(False)
        self.assertEqual(editor.proj['questions'][0]['status'],'review')
        self.assertNotIn('manualReview',editor.proj['questions'][0])
