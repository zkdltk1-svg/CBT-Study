"""Folder lookup and deliberate-removal guards; synthetic files only."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from v3.source_files import resolve_source, image_files, refresh_sources, excluded_tail
from v3.book_candidates import run as scan
from v3.survey import sources


class SourceLookupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=self.enterContext(tempfile.TemporaryDirectory());self.root=Path(self.tmp)/'source';self.root.mkdir()
        refresh_sources()

    def make(self,name):
        p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);Image.new('RGB',(30,40),'white').save(p);return p

    def test_relocated_bare_name_and_explicit_path(self):
        p=self.make('20-1,2/page10.jpg')
        self.assertEqual(resolve_source(self.root,'page10.jpg'),p)
        self.assertEqual(resolve_source(self.root,'20-1,2/page10.jpg'),p)

    def test_flat_legacy_still_works(self):
        p=self.make('page.jpg');self.assertEqual(resolve_source(self.root,'page.jpg'),p)

    def test_ambiguous_relocated_name_is_rejected(self):
        self.make('a/page.jpg');self.make('b/page.jpg')
        with self.assertRaisesRegex(ValueError,'ambiguous'):resolve_source(self.root,'page.jpg')
        with self.assertRaisesRegex(ValueError,'duplicate'):image_files(self.root)

    def test_wrong_explicit_directory_does_not_guess_by_basename(self):
        self.make('new/page.jpg')
        self.assertFalse(resolve_source(self.root,'old/page.jpg').exists())

    def test_missing_file_is_not_fabricated(self):
        self.assertFalse(resolve_source(self.root,'absent.jpg').exists())

    def test_source_escape_rejected(self):
        for name in ('../page.jpg','a/../../page.jpg','/page.jpg','C:/page.jpg','C:page.jpg','\\\\host\\file.jpg'):
            with self.subTest(name=name),self.assertRaises(ValueError):resolve_source(self.root,name)

    def test_numeric_filename_order_is_independent_of_folder_name(self):
        self.make('z/page2.jpg');self.make('a/page10.jpg');(self.root/'ignore.pdf').write_bytes(b'not an image')
        self.assertEqual([p.name for p in image_files(self.root)],['page2.jpg','page10.jpg'])
        rows=list(sources(self.root))
        self.assertEqual([r[0] for r in rows],['z/page2.jpg','a/page10.jpg'])
        for _,_,im in rows:im.close()

    def test_recursive_scan_records_paths_and_guards_old_resume_order(self):
        self.make('round/page2.jpg');self.make('round/page10.jpg')
        markers=Path('private/v3/marker-training-v3');templates=Path('private/v3/verified-digit-training')
        with patch('v3.book_candidates.load_templates',return_value={}),patch('v3.book_candidates.detect_numbers',return_value=[]),\
             patch('v3.book_candidates.retry_gaps',side_effect=lambda im,det,found:found),patch('v3.book_candidates.detect_regions',return_value=[]):
            out=Path(self.tmp)/'out';result=scan(self.root,templates,markers,out)
            self.assertEqual(result['created'],2)
            self.assertEqual(json.loads((out/'pages/00001.json').read_text())['source'],'round/page2.jpg')
            (self.root/'round').rename(self.root/'renamed')
            with self.assertRaisesRegex(ValueError,'configuration'):scan(self.root,templates,markers,out)


class DeletedPageGuards(unittest.TestCase):
    def setUp(self):
        self.record=dict(index=12,source='p12.jpg',sourceSha256='digest',numbers=[],regions=[])
        self.exam=dict(number80Page=10,endBeforeNextHeading=12)
        self.policy={'p12.jpg':dict(page=12,source='p12.jpg',sha256='digest',nonQuestion=True,reason='explicit user exclusion')}

    def check(self,last=11):return excluded_tail(self.record,self.exam,self.policy,last)

    def test_explicit_empty_trailing_page_can_be_omitted(self):self.assertTrue(self.check())

    def test_no_policy_does_not_silently_skip_missing_source(self):
        self.policy={};self.assertFalse(self.check())

    def test_middle_gap_is_not_collapsed(self):
        with self.assertRaisesRegex(ValueError,'intermediate'):self.check(last=13)

    def test_numbered_page_cannot_be_excluded(self):
        self.record['numbers']=[dict(number=80)]
        with self.assertRaises(ValueError):self.check()

    def test_explanation_candidate_cannot_be_excluded(self):
        self.record['regions']=[dict(kind='explanation')]
        with self.assertRaises(ValueError):self.check()

    def test_stale_exclusion_or_missing_reason_rejected(self):
        for key,value in [('page',13),('sha256','different'),('reason',''),('nonQuestion',False)]:
            with self.subTest(key=key):
                original=copy.deepcopy(self.policy);self.policy['p12.jpg'][key]=value
                with self.assertRaises(ValueError):self.check()
                self.policy=original

    def test_no_verified_final_question_page_rejected(self):
        self.exam.pop('number80Page')
        with self.assertRaises(ValueError):self.check()
