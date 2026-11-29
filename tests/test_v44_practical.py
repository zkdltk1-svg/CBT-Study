"""Synthetic V4.4 scans and source-bound export checks."""
import copy
import hashlib
import io
import json
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont

from v3.practical.analyze_sitting import analyze_sitting, detect_marks
from v3.practical.export_practical import export_practical, review_fingerprints


PURPLE = '#8638a0'
FONT = ImageFont.load_default(size=37)


def page():
    return Image.new('RGB', (1000, 1429), 'white')


def body(draw, y):
    draw.line((70, y, 510, y), fill='black', width=3)
    draw.line((70, y + 18, 480, y + 18), fill='black', width=3)


def prompt(draw, y, number):
    draw.text((65, y), f'{number:02d}', font=FONT, fill=PURPLE, spacing=0)
    draw.text((840, y), '[5 pt]', font=FONT, fill='black')
    body(draw, y + 100)


def solution(draw, y):
    for x in range(65, 940, 9):
        draw.rectangle((x, y, x + 3, y + 2), fill=PURPLE)
    for top, color in ((y + 40, PURPLE), (y + 145, 'black')):
        draw.rounded_rectangle((65, top, 170, top + 31), radius=15, fill=color)
        draw.text((83, top + 2), 'XX +', font=ImageFont.load_default(size=21), fill='white')
        body(draw, top + 55)


def sha(data):
    return hashlib.sha256(data).hexdigest()


class PracticalTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / 'input'
        self.source.mkdir()
        a, b, c = page(), page(), page()
        draw = ImageDraw.Draw(a)
        prompt(draw, 210, 1)
        solution(draw, 400)
        body(ImageDraw.Draw(b), 200)
        draw = ImageDraw.Draw(c)
        body(draw, 120)
        prompt(draw, 470, 2)
        solution(draw, 680)
        self.paths = []
        for index, image in enumerate((a, b, c), 1):
            path = self.source / f'{index}.jpg'
            image.resize((2145, 3065), Image.Resampling.BILINEAR).save(path, quality=90)
            self.paths.append(path)
        self.manifest = analyze_sitting(self.paths, first_page=11, expected_count=2)
        for q, kind in zip(self.manifest['questions'], ('written', 'calculation')):
            q['questionType'] = kind
        self.output = self.root / 'bank.zip'

    def reviewed(self):
        fingerprints = review_fingerprints(self.source, self.manifest)
        items = []
        for q in self.manifest['questions']:
            warnings = (q['qualityWarnings'] + q['continuationWarnings'] +
                        q['artifactWarnings'] + self.manifest['warnings'])
            items.append(dict(number=q['number'], fingerprint=fingerprints[q['number']],
                              status='REVIEWED_PASS', reviewedAnswer='self', reviewer='Synthetic fixture',
                              sourceCompared=True, boundariesChecked=True, answerOwnershipChecked=True,
                              resolutions=[dict(code=w['code'], outcome='source-verified',
                                                reason='Compared against fixture boundaries') for w in warnings]))
        return dict(items=items)

    def export(self, review=None):
        return export_practical(self.source, self.manifest,
                                self.reviewed() if review is None else review, self.output,
                                year=2025, exam_round=2)

    def test_detect_markers_at_scan_resolution(self):
        with Image.open(self.paths[0]) as image:
            marks = detect_marks(image)
        self.assertEqual({m.kind for m in marks},
                         {'number', 'points', 'divider', 'answer', 'explanation'})
        number = next(m for m in marks if m.kind == 'number')
        self.assertEqual(number.number, 1)
        self.assertAlmostEqual(number.box[0], 65 * 2.145, delta=12)

    def test_all_twenty_number_templates(self):
        scan = page()
        draw = ImageDraw.Draw(scan)
        for number in range(1, 21):
            draw.text((65, 20 + number * 65), f'{number:02d}', font=FONT, fill=PURPLE)
        self.assertEqual([m.number for m in detect_marks(scan) if m.kind == 'number'],
                         list(range(1, 21)))

    def test_continuation_stops_at_next_question(self):
        self.assertFalse(self.manifest['automaticApproval'])
        self.assertEqual(self.manifest['warnings'], [])
        a, b = self.manifest['questions']
        self.assertEqual(a['qualityWarnings'], [])
        self.assertEqual(a['pageRange'], [11, 13])
        self.assertEqual([r['page'] for r in a['images']], [11])
        self.assertEqual([r['page'] for r in a['explanations']], [11, 12, 13])
        self.assertEqual(a['explanations'][-1]['box'][3], b['numberBox'][1])
        self.assertLessEqual(a['images'][0]['box'][3], a['markers']['answer']['box'][1])
        self.assertEqual(a['continuationWarnings'], [{'code': 'explanation-continues'}])
        self.assertEqual(b['continuationWarnings'], [{'code': 'end-of-input-boundary'}])

    def test_missing_markers_and_sequence_warn(self):
        scan = page()
        prompt(ImageDraw.Draw(scan), 300, 3)
        path = self.source / 'incomplete.png'
        scan.save(path)
        manifest = analyze_sitting([path], expected_count=1)
        q, = manifest['questions']
        self.assertEqual(q['explanations'], [])
        self.assertIsNone(q['answerPage'])
        self.assertEqual({w['code'] for w in q['qualityWarnings']},
                         {'missing-divider', 'missing-answer', 'missing-explanation'})
        self.assertEqual(manifest['warnings'], [{'code': 'question-number-sequence'}])

    def test_prompt_and_answer_can_cross_page_boundary(self):
        a, b = page(), page()
        prompt(ImageDraw.Draw(a), 1100, 1)
        draw = ImageDraw.Draw(b)
        body(draw, 120)
        solution(draw, 270)
        paths = [self.source / f'cross-{i}.png' for i in range(2)]
        for image, path in zip((a, b), paths):
            image.save(path)
        q, = analyze_sitting(paths, expected_count=1)['questions']
        self.assertEqual([r['page'] for r in q['images']], [1, 2])
        self.assertEqual([r['page'] for r in q['explanations']], [2])
        self.assertEqual(q['answerPage'], 2)
        self.assertIn({'code': 'prompt-continues'}, q['continuationWarnings'])

    def test_solution_markers_before_first_number_require_review(self):
        a, b = page(), page()
        solution(ImageDraw.Draw(a), 300)
        draw = ImageDraw.Draw(b)
        body(draw, 120)
        prompt(draw, 470, 1)
        solution(draw, 680)
        paths = [self.source / f'leading-{i}.png' for i in range(2)]
        for image, path in zip((a, b), paths):
            image.save(path)
        manifest = analyze_sitting(paths, first_page=11, expected_count=1)
        q, = manifest['questions']
        self.assertEqual((q['number'], q['page'], q['answerPage']), (1, 12, 12))
        self.assertEqual(q['qualityWarnings'], [])
        self.assertEqual(manifest['warnings'], [{'code': 'unassigned-solution-markers'}])
        self.assertFalse(manifest['automaticApproval'])
        self.manifest = manifest
        q['questionType'] = 'written'
        review = self.reviewed()
        review['items'][0]['resolutions'] = [
            r for r in review['items'][0]['resolutions'] if r['code'] != 'unassigned-solution-markers'
        ]
        with self.assertRaisesRegex(ValueError, 'unresolved audit warning: unassigned-solution-markers'):
            self.export(review)
        self.assertFalse(self.output.exists())

    def test_missing_or_duplicate_number_across_continuation(self):
        for duplicate in (False, True):
            with self.subTest(duplicate=duplicate):
                a, b = page(), page()
                draw = ImageDraw.Draw(a)
                prompt(draw, 210, 1)
                solution(draw, 400)
                draw = ImageDraw.Draw(b)
                body(draw, 120)
                if duplicate:
                    prompt(draw, 340, 1)
                else:
                    body(draw, 440)
                solution(draw, 540)
                prompt(draw, 975, 2 if duplicate else 3)
                solution(draw, 1090)
                paths = [self.source / f'sequence-{i}.png' for i in range(2)]
                for image, path in zip((a, b), paths):
                    image.save(path)
                self.manifest = analyze_sitting(paths, first_page=11,
                                                expected_count=2 if duplicate else 3)
                questions = self.manifest['questions']
                self.assertFalse(self.manifest['automaticApproval'])
                self.assertEqual([q['number'] for q in questions], [1, 1, 2] if duplicate else [1, 3])
                self.assertEqual(self.manifest['warnings'], [{'code': 'question-number-sequence'}])
                first, last = questions[0], questions[-1]
                self.assertEqual([r['page'] for r in first['explanations']], [11, 12])
                boundary = questions[1]['numberBox'][1]
                self.assertEqual(first['explanations'][-1]['box'][3], boundary)
                self.assertEqual(first['qualityWarnings'], [] if duplicate else [
                    {'code': 'ambiguous-divider'}, {'code': 'ambiguous-answer'},
                    {'code': 'ambiguous-explanation'},
                ])
                self.assertEqual(last['qualityWarnings'], [])
                for q in questions:
                    q['questionType'] = 'written'
                if duplicate:
                    with self.assertRaisesRegex(ValueError, 'duplicate or unordered'):
                        self.export()
                else:
                    review = self.reviewed()
                    for decision in review['items']:
                        decision['resolutions'] = [
                            r for r in decision['resolutions'] if r['code'] != 'question-number-sequence'
                        ]
                    with self.assertRaisesRegex(ValueError, 'unresolved audit warning: question-number-sequence'):
                        self.export(review)
                self.assertFalse(self.output.exists())

    def test_export_structure_hashes_and_pixels(self):
        review = self.reviewed()
        result = self.export(review)
        self.assertEqual(result, dict(questions=2, sha256=sha(self.output.read_bytes())))
        with zipfile.ZipFile(self.output) as archive:
            self.assertIsNone(archive.testzip())
            self.assertTrue(all(i.compress_type == zipfile.ZIP_STORED for i in archive.infolist()))
            data = archive.read('bank.json')
            self.assertEqual(archive.read('bank.sha256').decode(), sha(data))
            bank = json.loads(data)
            self.assertEqual(bank['format'], 1)
            self.assertEqual(set(archive.namelist()), {'bank.json', 'bank.sha256', *bank['hashes']})
            self.assertEqual([q['type'] for q in bank['questions']], ['written', 'calculation'])
            for q, decision in zip(bank['questions'], review['items']):
                audit = q['sourceReviewAudit']
                self.assertEqual(audit['schema'], 1)
                self.assertEqual(q['provenance']['reviewPolicy'], 'source-bound-v1')
                self.assertEqual(q['options'], [])
                self.assertEqual(q['answer'], dict(kind='self', ids=[], page=q['page']))
                self.assertEqual(audit['reviewedAnswer'], 'self')
                self.assertEqual(audit['answerAudit'], {'acceptedValue': 'self'})
                self.assertEqual(audit['fingerprint'], decision['fingerprint'])
                self.assertEqual(audit['reviewFingerprint'], audit['fingerprint'])
                self.assertIs(audit['automaticApproval'], False)
                for key in ('sourceCompared', 'boundariesChecked', 'answerOwnershipChecked',
                            'requiredExplanation'):
                    self.assertIs(audit[key], True)
                for field in ('images', 'explanations'):
                    self.assertEqual(q[field], audit[field])
                refs = q['images'] + q['explanations']
                self.assertEqual(set(audit['imageHashes']), set(refs))
                for ref, area in zip(refs, q['provenance']['areas']):
                    data = archive.read(ref)
                    self.assertEqual(sha(data), bank['hashes'][ref])
                    self.assertEqual(sha(data), audit['imageHashes'][ref])
                    source = self.source / area['sourceFile']
                    self.assertEqual(sha(source.read_bytes()), audit['sourceHashes'][source.name])
                    with Image.open(io.BytesIO(data)) as actual, Image.open(source) as original:
                        self.assertEqual(actual.tobytes(), original.crop(area['pixelBox']).tobytes())

    def test_missing_or_incomplete_reviews_are_rejected(self):
        review = self.reviewed()
        with self.assertRaisesRegex(ValueError, 'exactly'):
            self.export(dict(items=review['items'][1:]))
        for field, value in (('status', 'REVIEW'), ('boundariesChecked', False),
                             ('reviewedAnswer', 1), ('reviewer', ' ')):
            with self.subTest(field=field):
                bad = copy.deepcopy(review)
                bad['items'][0][field] = value
                with self.assertRaises(ValueError):
                    self.export(bad)
        self.assertFalse(self.output.exists())

    def test_requires_one_source_verified_resolution_per_warning(self):
        for resolutions in ([], [{'code': 'explanation-continues', 'outcome': 'ignored', 'reason': 'x'}]):
            with self.subTest(resolutions=resolutions):
                review = self.reviewed()
                review['items'][0]['resolutions'] = resolutions
                with self.assertRaisesRegex(ValueError, 'unresolved audit warning'):
                    self.export(review)
        review = self.reviewed()
        review['items'][0]['resolutions'] *= 2
        with self.assertRaisesRegex(ValueError, 'unresolved audit warning'):
            self.export(review)

    def test_stale_review_rejects_geometry_classification_and_warnings(self):
        review = self.reviewed()
        original = copy.deepcopy(self.manifest)
        for key in ('images', 'questionType', 'continuationWarnings'):
            with self.subTest(key=key):
                self.manifest = copy.deepcopy(original)
                q = self.manifest['questions'][0]
                if key == 'images':
                    q[key][0]['box'][1] += 1
                elif key == 'questionType':
                    q[key] = 'calculation'
                else:
                    q[key] = []
                with self.assertRaisesRegex(ValueError, 'stale'):
                    self.export(review)

    def test_source_mutation_even_on_continuation_page(self):
        review = self.reviewed()
        with self.paths[1].open('ab') as stream:
            stream.write(b'modified')
        with self.assertRaisesRegex(ValueError, 'source hash mismatch'):
            self.export(review)

    def test_cannot_export_invalid_even_when_reviewed(self):
        q = self.manifest['questions'][0]
        q['explanations'][0]['box'][0] = -1
        with self.assertRaisesRegex(ValueError, 'invalid crop'):
            self.export()
        q['explanations'] = []
        with self.assertRaisesRegex(ValueError, 'required explanations'):
            self.export()

    def test_existing_output_is_preserved(self):
        self.output.write_bytes(b'existing')
        with self.assertRaisesRegex(ValueError, 'output exists'):
            self.export()
        self.assertEqual(self.output.read_bytes(), b'existing')


if __name__ == '__main__':
    unittest.main()
