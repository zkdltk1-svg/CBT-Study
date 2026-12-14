"""Pause, resume and recheck a real synthetic PDF with the local V2 cache."""
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import bank
from v2.pipeline import Job


@unittest.skipUnless(os.name == 'nt' and importlib.util.find_spec('pymupdf'),
                     'The V2 job uses Windows file locking and the optional PyMuPDF reader')
class Pipeline(unittest.TestCase):
    def test_checkpoint_keeps_human_correction_across_cached_run(self):
        import pymupdf
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch('v2.pipeline.ROOT', root))
        pdf = root / 'practice.pdf'
        with pymupdf.open() as doc:
            page = doc.new_page(width=640, height=840)
            page.insert_text((50, 100), '1. Which option is printed on this synthetic example?')
            for n in range(10):
                page.insert_text((50, 136 + n*24),
                                 f'Line {n} with long sample content for the native text extraction check.')
            page.insert_text((50, 444), '해설 예시 문장', fontname='korea')
            page.insert_text((50, 485), '정답 2', fontname='korea')
            doc.save(pdf)
        original = bank.fingerprint(pdf)
        job = Job(pdf, progress=lambda _: None, cancel=lambda: True)
        result = job.run(retry=False, export_banks=False)
        self.assertTrue(job.path.is_file())
        self.assertEqual(result['v2stage'], 'paused-survey')

        first = Job(pdf, progress=lambda _: None)
        obj = first.run(retry=False, export_banks=False)
        self.assertEqual(obj['engineErrors'], [])
        self.assertEqual(len(obj['questions']), 1)
        item = obj['questions'][0]
        self.assertEqual(item['status'], 'review')
        self.assertEqual(item['answer']['ids'], [2])
        item.update(certificate='Fixture', year='2026', round='1', subject='Fixture',
                    areas=[[1, [0, .08, 1, .49]]], solutions=[[1, [0, .50, 1, .68]]],
                    status='ready', reasons=[], manualEdited=True, rev=item['rev'] + 1)
        item['manualReview'] = dict(reviewer='synthetic fixture', automaticApproval=False,
                                    sourceCompared=True, fingerprint=bank.review_fingerprint(obj, item))
        bank.save_json(first.path, obj)
        with sqlite3.connect(first.folder / 'cache.sqlite') as db:
            cache = db.execute("select key,payload from cache where key like 'extract:%'").fetchall()
        db.close()
        self.assertEqual(len(cache), 1)
        second = Job(pdf, progress=lambda _: None)
        after = second.run(retry=True, export_banks=True)
        self.assertEqual(bank.fingerprint(pdf), original)
        retained, = after['questions']
        self.assertEqual(retained['status'], 'ready')
        self.assertEqual(retained['manualReview'], item['manualReview'])
        self.assertTrue(bank.manual_review_matches(after, retained))
        status = json.loads((job.folder / 'validation.json').read_text(encoding='utf8'))
        self.assertEqual((status['retainedApproved'], status['automaticallyApproved']), (1, 0))
        self.assertEqual(len(list((job.folder / 'banks').glob('*.zip'))), 1)
        with sqlite3.connect(first.folder / 'cache.sqlite') as db:
            self.assertEqual(cache, db.execute("select key,payload from cache where key like 'extract:%'").fetchall())
        db.close()
