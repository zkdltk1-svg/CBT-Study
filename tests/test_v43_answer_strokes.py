"""Synthetic negatives plus fixed original printed-answer evidence."""
from v3.source_files import resolve_source
import json
import unittest
from pathlib import Path
import numpy as np
from v3.answer_strokes import classify_stroke, stroke
from v3.visual import read_image, read_gray


class StrokeEvidenceTests(unittest.TestCase):
    def test_blank_or_multiple_rings_cannot_supply_a_number(self):
        self.assertIsNone(stroke(np.full((28,35),255,dtype='uint8')))
        import cv2
        image=np.full((30,50),255,dtype='uint8')
        for x in (12,37):cv2.circle(image,(x,15),8,0,1)
        self.assertIsNone(stroke(image))

    def test_printed_digits_in_fixed_original_examples(self):
        source=Path('private/input/찐합격 소방설비기사 7개년 과년도 전기1-7 필기')
        markers=Path('private/v3/marker-training-v3')
        base=Path('private/v3/quality-regression-20261127/batch-final')
        if not source.exists() or not base.exists():self.skipTest('missing original source or frozen prior batch')
        templates=[read_gray(markers/f'answer-{i}.png') for i in range(1,5)]
        for folder,number,value in [('03-2025-round-3',21,3),('03-2025-round-3',39,3),
                ('04-2024-round-1',11,3),('04-2024-round-1',31,3),
                ('04-2024-round-1',53,1),('05-2024-round-2',20,4)]:
            with self.subTest(folder=folder,number=number):
                q=next(q for q in json.loads((base/folder/'quality/ownership.json').read_text(encoding='utf8'))['questions'] if q['number']==number)
                answer=q['answer_region'][0]
                result=classify_stroke(read_image(resolve_source(source, answer['source'])),answer,templates)
                self.assertEqual(result['value'],value)
                self.assertGreaterEqual(result['score'],.8)
                self.assertGreaterEqual(result['margin'],.12)
