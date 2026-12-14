"""End-to-end release fixtures contain only generated shapes and explicit synthetic decisions."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from PIL import Image, ImageDraw

import bank
import publish_reviewed as release
import review_workflow as review


def approve(proj, item):
    item.update(status='ready', reasons=[], manualEdited=True)
    item['manualReview'] = dict(reviewer='fixture', sourceCompared=True, automaticApproval=False,
                                fingerprint=bank.review_fingerprint(proj, item))
    item['provenance'] = dict(boundaryVerified=True, answerVerified=True, choicesObserved=item['options'])


def fixture(folder, *, pdf=False):
    source = folder / 'pages'
    source.mkdir()
    images = []
    for i in range(1, 5):
        image = Image.new('RGB', (300, 440), 'white')
        draw = ImageDraw.Draw(image)
        for y in [35, 265]:
            draw.rectangle((30, y, 90 + 14 * i, y + 50), fill='#156589')
            draw.text((40, y + 8), f'Page {i}', fill='white')
        image.save(source / f'{i}.jpg')
        images.append(image)
    if pdf:
        path = folder / 'source.pdf'
        images[0].save(path, 'PDF', save_all=True, append_images=images[1:])
        proj = bank.project(path)
    else:
        proj = bank.jpg_project(source)
    for i, (year, sitting, number) in enumerate([
            ('2025', '1', 1), ('2025', '1회', 3), ('2025', '2회', 1), ('2026', '1회', 1)], 1):
        meta = dict(certificate='연습', year=year, round=sitting, subject='합성 과목')
        item = bank.question(number, [i, [0, 0, 1, .48]], meta)
        item.update(solutions=[[i, [0, .52, 1, 1]]], answer=dict(kind='single', ids=[i], page=i))
        if i != 3:
            approve(proj, item)
        proj['questions'].append(item)
    return proj


class Review(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.proj = fixture(self.root)
        self.q = self.proj['questions']
        self.target = self.root / 'new'

    def test_report_does_not_guess_coverage_or_expose_original_path(self):
        report = release.save_report(self.proj, self.root / 'report.json')
        self.assertEqual((report['eligible'], report['held']), (3, 1))
        self.assertEqual(len(report['numberGaps']), 1)
        self.assertEqual(report['numberGaps'][0]['first'], 2)
        self.assertFalse(report['automaticApproval'] or report['coverageVerified'])
        self.assertNotIn('jpgRoot', json.dumps(report))
        self.assertNotIn('manualReview', json.dumps(report))
        with self.assertRaises(FileExistsError):
            release.save_report(self.proj, self.root / 'report.json')

    def test_equal_area_and_reused_id_are_both_held(self):
        self.q[2]['areas'] = self.q[0]['areas']
        self.q[2]['id'] = self.q[1]['id']
        rows = review.assess(self.proj)['rows']
        self.assertIn(review.SAME_AREA, rows[0]['issues'])
        self.assertIn('중복 문항 ID', rows[1]['issues'])
        self.assertTrue(rows[3]['eligible'])

    def test_ambiguous_number_requires_review_but_distinct_subjects_do_not(self):
        self.q[1].update(number=1, round='제 01 회')
        self.assertIn(review.DUPLICATE, review.assess(self.proj)['rows'][0]['issues'])
        self.q[1]['subject'] = '별도 과목'
        self.assertTrue(review.assess(self.proj)['rows'][0]['eligible'])
        self.assertIn(review.INVALID_REVIEW, review.assess(self.proj)['rows'][1]['issues'])

    def test_bulk_edits_invalidate_only_changed_rows_and_cannot_approve(self):
        before = deepcopy(self.proj)
        result, changed = review.with_metadata(self.proj, [0, 1, 3], dict(subject='다른 과목'))
        for i in changed:
            item = result['questions'][i]
            self.assertEqual(item['rev'], 2)
            self.assertEqual(item['status'], 'review')
            self.assertNotIn('manualReview', item)
            self.assertFalse(item['provenance']['answerVerified'])
            self.assertFalse(item['provenance']['boundaryVerified'])
        self.assertEqual(changed, [0, 1, 3])
        self.assertEqual(before, self.proj)
        self.assertEqual(result['questions'][2], self.q[2])
        self.assertEqual(review.with_metadata(self.proj, [0], dict(year='2025'))[1], [])
        for values in (dict(status='ready'), dict(year='20x6'), dict(round='0'), dict(subject='')):
            with self.assertRaises(ValueError):
                review.with_metadata(self.proj, [0], values)

    def test_collision_aborts_all(self):
        before = deepcopy(self.proj)
        with self.assertRaises(ValueError):
            review.with_metadata(self.proj, [1, 3], dict(year='2025'))
        self.assertEqual(self.proj, before)

    def test_template_never_transfers_decisions_and_reuse_is_idempotent(self):
        q = self.q[0]
        template = review.layout(q)
        self.assertEqual(set(template), {'schema', 'areas', 'solutions'})
        original = dict(self.proj, questions=[q])
        meta = {key: q[key] for key in review.FIELDS}
        result = review.apply_layout(original, template, range(1, 4), meta, 1)
        new = result['questions'][1]
        self.assertEqual(new['answer']['kind'], 'unknown')
        self.assertFalse({'manualReview', 'provenance'} & new.keys())
        self.assertEqual(new['status'], 'review')
        self.assertEqual(new['number'], 2)
        new['areas'][0][1][0] = .1
        self.assertEqual(q['areas'][0][1][0], 0)
        new['areas'][0][1][0] = 0
        again = review.apply_layout(result, template, range(1, 4), meta, 1)
        self.assertEqual(len(again['questions']), 3)
        for invalid in (dict(template, answer='1'), dict(template, areas=[[0, 0, 1, 1]]),
                        dict(template, solutions=[[.5, 0, -1, .6]])):
            with self.assertRaises(ValueError):
                review.checked_layout(invalid)

    def test_changed_source_rejected_even_on_cached_scan(self):
        cache = self.root / 'cache'
        item = self.q[0]
        meta = {key: item[key] for key in review.FIELDS}
        with bank.open_document(self.proj) as doc, patch('bank.detect', return_value=[deepcopy(item)]) as detect:
            def scan(**kw):
                return review.scan_page(self.proj, doc, 1, 2, meta, 'choice', cache, **kw)
            first, cached = scan()
            self.assertFalse(cached)
            next_items, cached = scan()
            self.assertTrue(cached)
            self.assertEqual(detect.call_count, 1)
            self.assertEqual(first[0]['id'], next_items[0]['id'])
            self.assertNotIn('manualReview', next_items[0])
            self.assertEqual(next_items[0]['status'], 'review')
            scan(fresh=True)
            self.assertEqual(detect.call_count, 2)
            meta['year'] = '2027'
            scan()
            self.assertEqual(detect.call_count, 3)
            (self.root / 'pages/1.jpg').write_bytes(b'changed')
            with self.assertRaises(ValueError):
                scan()

    def test_duplicate_candidates_preserve_edits_and_empty_retry_is_distinct(self):
        result = review.merge_candidates(self.proj, [], 4)
        self.assertEqual(result['unrecognizedPages'], [4])
        item = deepcopy(self.q[-1])
        item['id'] = 'candidate'
        retry = review.merge_candidates(result, [item], 4)
        self.assertEqual(retry['unrecognizedPages'], [])
        self.assertEqual(retry['questions'], self.q)

    def test_publish_three_scopes_with_stable_ids_and_metadata(self):
        before = deepcopy(self.proj)
        result = release.publish(self.proj, self.target, ['sitting', 'year', 'book'])
        self.assertEqual((result['released'], result['held']), (3, 1))
        self.assertEqual(result['verification']['matches'], 3)
        self.assertEqual(result['verification']['question_rows'], 9)
        self.assertEqual(result['verification']['failures'], 0)
        self.assertEqual(self.proj, before)
        seen = set()
        for item in result['files']:
            with zipfile.ZipFile(self.target / item['file']) as archive:
                data = json.loads(archive.read('bank.json'))
                self.assertEqual(item['id'], data['id'])
                for q in data['questions']:
                    self.assertEqual(q['id'], q['permanentId'])
                    self.assertEqual(q['status'], 'ready')
                    self.assertNotIn('areas', q)
                    self.assertFalse(q['manualReview']['automaticApproval'])
                    seen.add(q['id'])
        self.assertEqual(seen, {self.q[i]['id'] for i in [0, 1, 3]})
        self.assertEqual(json.loads((self.target / 'release.json').read_text(encoding='utf8')), result)

    def test_pdf_explicit_subset_can_be_nonconsecutive_and_has_no_sources_or_pending(self):
        folder = self.root / 'pdf'
        folder.mkdir()
        obj = fixture(folder, pdf=True)
        result = release.publish(obj, self.target, ['book'], indices=[0, 1, 2])
        self.assertEqual((result['released'], result['held'], result['omitted']), (2, 1, 1))
        self.assertEqual(result['verification']['pngs'], 4)

    def test_split_before_limit_and_all_parts_verified(self):
        result = release.publish(self.proj, self.target, ['book'], limit=17000)
        self.assertGreater(len(result['files']), 1)
        self.assertEqual(sum(item['questions'] for item in result['files']), 3)
        self.assertTrue(all(item['bytes'] <= 17000 for item in result['files']))

    def test_never_overwrite_or_write_inside_source(self):
        self.target.mkdir()
        with self.assertRaises(FileExistsError):
            release.publish(self.proj, self.target)
        with self.assertRaises(ValueError):
            release.publish(self.proj, self.root / 'pages/output')

    def test_missing_stale_or_automatic_decisions_never_publish(self):
        self.q[0].pop('manualReview')
        self.q[1]['manualReview']['automaticApproval'] = True
        self.q[3]['answer']['ids'] = [2]
        with self.assertRaises(ValueError):
            release.publish(self.proj, self.target)
        self.assertFalse(self.target.exists())

    def test_changed_page_even_outside_subset_aborts_without_partial_files(self):
        def swap(stage, done, total):
            if stage == 'ZIP과 문항 대응 검사':
                (self.root / 'pages/3.jpg').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            release.publish(self.proj, self.target, progress=swap)
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.root.glob('.cbt-release-*')), [])

    def test_cancellation_and_archive_validation_failure_leave_no_result(self):
        def stop(stage, done, total):
            if '작성' in stage:
                raise InterruptedError()
        with self.assertRaises(InterruptedError):
            release.publish(self.proj, self.target, progress=stop)
        with patch('publish_reviewed.audit_delivery', return_value={'summary': {'failures': 1}}):
            with self.assertRaises(ValueError):
                release.publish(self.proj, self.target)
        self.assertFalse(self.target.exists())

    def test_cli_filters_and_keeps_checkpoint_bytes(self):
        path = self.root / 'saved.json'
        bank.save_json(path, self.proj)
        original = path.read_bytes()
        with patch('builtins.print'):
            release.main(['publish', str(path), str(self.target), '--year', '2025',
                          '--round', '01', '--subject', '합성 과목', '--scope', 'year'])
        manifest = json.loads((self.target / 'release.json').read_text(encoding='utf8'))
        self.assertEqual(manifest['released'], 2)
        self.assertEqual(path.read_bytes(), original)
