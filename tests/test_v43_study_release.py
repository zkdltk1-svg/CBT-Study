import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from PIL import Image, ImageDraw
from bank import jpg_project
from v3.reviewed_release import issue
from v3.jpg_editor import study_workflow


class StudyReleaseTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.root/'original'
        self.source.mkdir()
        self.exam = dict(year=2024, roundPrinted='1', expectedQuestions=3, examDatePrinted='2024-01-01')
        self.archive = self.root/'reviewed.zip'
        self.bank = dict(format=1, id='trusted-bank', title='Test', version=2, questions=[], hashes={})
        with zipfile.ZipFile(self.archive,'w') as archive:
            for n in (1, 2):
                source = self.source/f'{n}.jpg'
                im = Image.new('RGB',(120,120),'white')
                drawer = ImageDraw.Draw(im)
                drawer.text((15,15),f'Q{n}',fill='black')
                drawer.text((15,75),f'A{n}',fill='black')
                im.save(source)
                q = dict(number=n, status='ready', reasons=[], year=2024, round='1회', subject='example',
                         answer=dict(kind='single',ids=[n],page=n), options=[1,2,3,4],
                         provenance=dict(validationStatus='REVIEWED_PASS',automaticApproval=False,areas=[]))
                with Image.open(source) as original:
                    for kind, box in [('images',[0,0,120,60]),('explanations',[0,60,120,120])]:
                        name = f'{n}-{kind}.png'
                        path = self.root/name
                        original.crop(box).save(path)
                        data = path.read_bytes()
                        archive.writestr(name,data)
                        self.bank['hashes'][name] = self.sha(data)
                        q[kind] = [name]
                        q['provenance']['areas'].append(dict(kind=kind,order=0,sourceFile=source.name,
                            sourceSha256=self.sha(source.read_bytes()),pixelBox=box))
                self.bank['questions'].append(q)
            data = json.dumps(self.bank).encode()
            archive.writestr('bank.json',data)
            archive.writestr('bank.sha256',self.sha(data))
        self.entry = dict(file=self.archive.name,sha256=self.sha(self.archive.read_bytes()),questions=2)
        self.proj = jpg_project(self.source)
        self.enterContext(patch('v3.reviewed_release.ROOT',self.root))

    def sha(self, data):
        return hashlib.sha256(data).hexdigest()

    def test_reviewed_archive_reissued_without_new_study_ids(self):
        path, passed, held = issue(self.proj,self.exam,self.root/'out',self.entry)
        self.assertEqual((passed,held),({1,2},{}))
        self.assertEqual(path.read_bytes(),self.archive.read_bytes())

    def test_changed_original_is_withheld_and_reduced_copy_uses_new_id(self):
        Image.new('RGB',(120,120),'red').save(self.source/'2.jpg')
        path, passed, held = issue(self.proj,self.exam,self.root/'out',self.entry)
        self.assertEqual(passed,{1})
        self.assertEqual(set(held),{2})
        with zipfile.ZipFile(path) as archive:
            subset=json.loads(archive.read('bank.json'))
            self.assertEqual([q['number'] for q in subset['questions']],[1])
            self.assertNotEqual(subset['id'],self.bank['id'])

    def test_pending_report_and_exam_archive_are_created_in_same_action(self):
        selection = (1,self.exam,self.source)
        candidate = dict(number=3,page=1,areas=[[1,[0,0,1,.4]]],answer={'kind':'unknown'},
                         reasons=['default review','answer-candidate-missing'])
        with patch('v3.reviewed_release.registry_entry',return_value=self.entry), patch('v3.jpg_editor.analyze',return_value=[candidate]):
            outcome=study_workflow(self.proj,selection,self.root/'result','exam')
        report=outcome['report']
        self.assertEqual(report['released'],[1,2])
        self.assertEqual(report['newlyApproved'],0)
        self.assertEqual(report['held'][0]['source'],'1.jpg')
        self.assertIn('answer-candidate-missing',report['held'][0]['reasons'])
        self.assertTrue((self.root/'result'/'study-bank.zip').is_file())
