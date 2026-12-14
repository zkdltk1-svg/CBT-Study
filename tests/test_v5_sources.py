"""Only temporary, generated pages and decisions are used here."""
from copy import deepcopy
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from PIL import Image, ImageDraw
import bank
from v3 import jpg_editor, source_files, reviewed_release


class SourceProtection(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.originals = self.root/'scans'
        self.originals.mkdir()
        self.pdf = self.root/'sample.pdf'
        self.output = self.root/'test.zip'
        self.image = Image.new('RGB', (360, 500), 'white')
        draw = ImageDraw.Draw(self.image)
        draw.rectangle((10, 50, 160, 90), fill='black')
        draw.rectangle((40, 320, 250, 460), fill='black')
        self.image.save(self.pdf, 'PDF')
        for n in [1, 2]:
            self.image.save(self.originals/f'{n}.jpg', 'JPEG')
        self.meta = dict(certificate='Fixture', year='2025', round='1회', subject='Example')
        self.q = bank.question(1, [1, [0, 0, 1, .48]], self.meta)
        self.q.update(solutions=[[1, [0, .5, 1, 1]]], answer=dict(kind='single', ids=[1], page=1),
                      status='ready', reasons=[])
        self.proj = bank.project(self.pdf)
        self.proj['questions'] = [self.q]
        self.jpg = bank.jpg_project(self.originals)
        self.jpg['questions'] = [deepcopy(self.q)]

    def test_pdf_replacement_blocks_even_ready(self):
        self.image.transpose(Image.Transpose.ROTATE_180).save(self.pdf, 'PDF')
        with self.assertRaises(ValueError):
            bank.export(self.proj, self.output)
        self.assertFalse(self.output.exists())

    def test_source_changed_while_creating_zip(self):
        real = bank.page_image
        def swap(*args):
            self.pdf.write_bytes(b'replaced')
            return real(*args)
        with patch('bank.page_image', side_effect=swap), self.assertRaises(ValueError):
            bank.export(self.proj, self.output)
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob('*.tmp')))

    def test_positive_roundtrip_and_no_overwrite(self):
        meta = bank.export(self.proj, self.output)
        with zipfile.ZipFile(self.output) as z:
            self.assertEqual(json.loads(z.read('bank.json')), meta)
            self.assertEqual(meta['pdfId'], bank.fingerprint(self.pdf))
            self.assertEqual(meta['questions'][0]['status'], 'ready')
        existing = self.output.read_bytes()
        with self.assertRaises(FileExistsError):
            bank.export(self.proj, self.output)
        self.assertEqual(existing, self.output.read_bytes())

    def test_jpg_index_changed_or_unvisited_page_replaced(self):
        bad = deepcopy(self.jpg)
        bad['jpgPages'].reverse()
        with self.assertRaises(ValueError):
            bank.export(bad, self.output)
        (self.originals/'2.jpg').write_bytes(b'not jpeg')
        with self.assertRaises(ValueError):
            bank.verify_project(self.jpg)
        self.assertFalse(self.output.exists())

    def test_jpg_header_required_even_for_matching_hash(self):
        self.image.save(self.originals/'2.jpg', 'PNG')
        with self.assertRaises(ValueError):
            bank.verify_project(bank.jpg_project(self.originals))

    def test_jpg_replaced_before_candidate_normalization(self):
        page=self.jpg['jpgPages'][0]
        area=dict(source='1.jpg', sourceSha256=page['sha256'], pixelBox=[0,0,100,150])
        q=dict(number=1, sourceFile='1.jpg', year=2025, round=1, date='2025-02-01',
               questionImages=[area], solutionImages=[], answerRegion=[])
        self.image.resize((720,1000)).save(self.originals/'1.jpg')
        with self.assertRaises(ValueError):
            jpg_editor.import_candidates(self.jpg,self.originals,dict(questions=[q]),'fixture')

    def test_question_numbers_pages_and_answers(self):
        self.assertEqual([],bank.checks(self.q))
        for patch in [dict(number=0),dict(number=-3),dict(number=True),dict(number='1.5'),
                      dict(subject=None),dict(options=[1,1,2]),
                      dict(areas=[[0,[0,0,1,.48]]]),
                      dict(answer=dict(page=2,kind='single',ids=[1])),
                      dict(answer=dict(page=1,kind='all',ids=[3])),
                      dict(answer=dict(page=1,kind='none',ids=[999])),
                      dict(answer=dict(page=1,kind='multiple',ids=[2,2])),
                      dict(answer=dict(page=1,kind='single',ids=[True])),
                      dict(type='written',options=[],answer=dict(page=1,kind='self',ids=[2]))]:
            with self.subTest(patch=patch):
                self.assertTrue(bank.checks(dict(self.q,**patch)))

    def test_quality_grade_alone_does_not_approve_candidates(self):
        from v2.quality import validate
        q=deepcopy(self.q)
        q.update(status='review',provenance=dict(choicesObserved=q['options'],answerVerified=True,
                  answerEvidence=[dict(value=1)],boundaryVerified=True))
        self.assertEqual(validate(q)['grade'],'A')
        self.assertEqual(q['status'],'review')
        self.assertTrue(q['reasons'])

    def test_native_answer_remains_pending(self):
        lines=[('1. Question',.1,.05),('① ② ③ ④',.32,.08),('정답 ①',.65,.1)]
        with bank.open_document(self.proj) as doc, patch('bank.native_lines',return_value=lines):
            found=bank.detect(doc,1,1,self.meta)
        self.assertEqual([q['status'] for q in found],['review'])
        self.assertTrue(found[0]['reasons'])

    def test_reviewed_source_protection(self):
        path=self.originals/'1.jpg'
        before=path.read_bytes()
        with self.assertRaises(ValueError):
            bank.save_json(path, self.jpg)
        self.assertEqual(before,path.read_bytes())

    def test_relocated_case_conflict_and_stale_path(self):
        (self.originals/'first').mkdir()
        (self.originals/'second').mkdir()
        a=self.originals/'first/001.jpg'
        b=self.originals/'second/001.JPG'
        self.image.save(a)
        source_files.refresh_sources()
        self.assertEqual(source_files.resolve_source(self.originals,'001.jpg'),a)
        a.rename(b)
        self.assertEqual(source_files.resolve_source(self.originals,'001.jpg'),b)
        self.image.save(a)
        source_files.refresh_sources()
        with self.assertRaises(ValueError):
            source_files.resolve_source(self.originals,'001.jpg')
        with self.assertRaises(ValueError):
            source_files.image_files(self.originals)

    def test_registry_duplicate_is_not_selected(self):
        entry=dict(year=2025,round='1')
        exam=dict(year=2025,roundPrinted='1')
        with patch('v3.reviewed_release.read',return_value={'banks':[entry,entry]}), self.assertRaises(ValueError):
            reviewed_release.registry_entry(exam)

    def test_manual_review_invalidated_by_answer_change(self):
        self.q['manualReview']=dict(reviewer='synthetic', sourceCompared=True, automaticApproval=False,
                                    fingerprint=bank.review_fingerprint(self.proj,self.q))
        self.q['answer']['ids']=[3]
        with self.assertRaisesRegex(ValueError,'다시 검수'):
            bank.export(self.proj,self.output)
        self.assertFalse(self.output.exists())

    def test_v2_export_cache_keeps_original_zip_and_increments_version(self):
        from v2.pipeline import Job
        from v2.store import Store
        from types import SimpleNamespace
        job=Job.__new__(Job)
        job.folder=self.root
        job.proj=self.proj
        job.store=Store(self.root)
        self.addCleanup(job.store.close)
        job.metrics=SimpleNamespace(sample=lambda:None)
        job.emit=lambda *args:None
        job.total_pages=1
        def export():
            job.export_groups()
            index=json.loads((self.root/'bank-index.json').read_text('utf8'))
            return self.root/'banks'/index[0]['file']
        first=export()
        original=first.read_bytes()
        self.assertEqual(first,export())
        self.q['rev']+=1
        self.q['answer']['ids']=[3]
        second=export()
        self.assertNotEqual(first,second)
        self.assertEqual(second,export())
        self.assertEqual(original,first.read_bytes())
        with zipfile.ZipFile(second) as z:
            self.assertEqual(json.loads(z.read('bank.json'))['version'],2)


class ReissueIntegrity(unittest.TestCase):
    def setUp(self):
        import test_v43_study_release as previous
        self.fixture=previous.StudyReleaseTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        with zipfile.ZipFile(self.fixture.archive) as z:
            self.images={p:z.read(p) for p in z.namelist() if p.endswith('.png')}

    def issue(self,extra=False):
        f=self.fixture
        data=json.dumps(f.bank).encode()
        with zipfile.ZipFile(f.archive,'w') as z:
            for p,v in self.images.items():
                z.writestr(p,v)
            z.writestr('bank.json',data)
            z.writestr('bank.sha256',f.sha(data))
            if extra:
                z.writestr('unexpected.txt','extra')
        f.entry['sha256']=f.sha(f.archive.read_bytes())
        return reviewed_release.issue(f.proj,f.exam,f.root/'deliver',f.entry)

    def test_legacy_order_optional_but_page_must_match(self):
        for q in self.fixture.bank['questions']:
            for a in q['provenance']['areas']:
                a.pop('order')
        self.fixture.bank['questions'][0]['answer']['page']=99
        _,passed,held=self.issue()
        self.assertEqual(passed,{2})
        self.assertIn('출처',held[1])

    def test_unverified_extra_does_not_pass_through(self):
        with self.assertRaisesRegex(ValueError,'검증되지 않은'):
            self.issue(extra=True)

    def test_overlap_and_missing_audit_both_held(self):
        first,second=self.fixture.bank['questions']
        first['provenance']['areas'][1]['pixelBox']=[0,0,120,60]
        second['provenance']['reviewPolicy']='source-bound-v1'
        path,passed,held=self.issue()
        self.assertIsNone(path)
        self.assertFalse(passed)
        self.assertIn('겹칩니다',held[1])
        self.assertIn('검수 근거',held[2])
