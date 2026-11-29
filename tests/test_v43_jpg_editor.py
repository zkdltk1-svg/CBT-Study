import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from PIL import Image, ImageDraw
from bank import export, jpg_project, open_document, page_image
from v3.jpg_editor import import_candidates


class JpgEditorTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        source = self.root/'images'
        source.mkdir()
        for name in ('10.jpg', '2.JPG'):
            im = Image.new('RGB', (2000, 600), 'white')
            draw = ImageDraw.Draw(im)
            draw.rectangle((40, 35, 290, 230), fill='black')
            draw.line((40, 365, 600, 520), fill='black', width=14)
            im.save(source/name)
        (source/'ignore.pdf').write_bytes(b'unrelated')
        self.proj = jpg_project(source)
        self.source = source.resolve()

    def candidate(self, number, answer):
        p, q = self.proj['jpgPages']
        im = lambda page, box: dict(source=page['file'], sourceSha256=page['sha256'], pixelBox=box)
        return dict(number=number, year=2022, round='2', date='2022-04', sourceFile=p['file'],
                    questionImages=[im(p,[0,0,900,300])], solutionImages=[im(q,[0,300,1200,600])],
                    answerCandidate=answer, answerRegion=[dict(source=q['file'])] if answer else [],
                    qualityWarnings=[] if answer else [dict(code='answer-candidate-missing')])

    def test_cross_page_import_and_export_only_reviewed_original_pixels(self):
        self.assertEqual([p['file'] for p in self.proj['jpgPages']], ['2.JPG', '10.jpg'])
        self.proj['questions'] = import_candidates(self.proj, self.source,
            dict(questions=[self.candidate(1,2), self.candidate(2,None)]), '시험')
        ready, pending = self.proj['questions']
        self.assertEqual(ready['answer'], dict(kind='single', ids=[2], page=2))
        self.assertEqual(pending['status'], 'review')
        self.assertIn('answer-candidate-missing', pending['reasons'])
        path = self.root/'bank.zip'
        with self.assertRaisesRegex(ValueError,'원문 대조'):
            export(self.proj, path)
        ready.update(status='ready', reasons=[], subject='과목')
        export(self.proj, path)
        with zipfile.ZipFile(path) as z:
            bank = json.loads(z.read('bank.json'))
            self.assertEqual([q['number'] for q in bank['questions']], [1])
            q = bank['questions'][0]
            self.assertEqual(q['explanationPages'], [2])
            with z.open(q['explanations'][0]) as stream, Image.open(stream) as image:
                self.assertEqual(image.size, (1200,300))

    def test_changed_source_blocks_read_and_original_folder_blocks_export(self):
        with self.assertRaisesRegex(ValueError, '원본 폴더'):
            export(self.proj, self.source/'output.zip')
        (self.source/'2.JPG').write_bytes(b'changed')
        with open_document(self.proj) as doc, self.assertRaisesRegex(ValueError,'변경'):
            page_image(doc,1)
