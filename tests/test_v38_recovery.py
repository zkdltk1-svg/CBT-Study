import unittest
import json
import tempfile
from unittest.mock import patch

import numpy as np
import cv2
from pathlib import Path
from v3.recover_questions import trim_detached_footer, recover
from v3.visual import read_image
from v3.trim_solutions import trim, trim_detached_top_speck, trim_exam_opening_header
from PIL import Image


class DetachedFooterTests(unittest.TestCase):
    def test_detached_footer_removed_without_cutting_body(self):
        image = np.full((1000, 600, 3), 255, dtype=np.uint8)
        image[780:800, 70:350] = 0
        image[820:840, 70:350] = 0
        image[920:935, 100:250] = 0
        box = trim_detached_footer(image, [0, .75, .5, .95])
        self.assertGreaterEqual(box[3], .84)
        self.assertLess(box[3], .92)

    def test_content_near_bottom_without_gap_is_preserved(self):
        image = np.full((1000, 600, 3), 255, dtype=np.uint8)
        image[890:905, 70:200] = 0
        image[918:930, 70:200] = 0
        box = [0, .87, .5, .95]
        self.assertEqual(box, trim_detached_footer(image, box))

    def test_nearby_repeated_badge_supports_shorter_gap(self):
        image = np.full((1000, 600, 3), 255, dtype=np.uint8)
        image[890:905, 70:200] = 0
        cv2.circle(image, (130, 933), 15, (0, 0, 0), -1)
        box = trim_detached_footer(image, [0, .87, .5, .95])
        self.assertGreaterEqual(box[3], .905)
        self.assertLess(box[3], .918)

    def test_real_footer_does_not_include_year_badge(self):
        paths = list(Path('private/input').rglob('210328.jpg'))
        if not paths:
            self.skipTest('private source image unavailable')
        image = read_image(paths[0])
        box = trim_detached_footer(image, [0, .79425, .5036, .94])
        self.assertGreater(box[3], .89)
        self.assertLess(box[3], .91)

    def test_real_short_gap_footer_keeps_final_choice(self):
        paths = list(Path('private/input').rglob('210347.jpg'))
        if not paths:
            self.skipTest('private source image unavailable')
        image = read_image(paths[0])
        box = trim_detached_footer(image, [.4605, .8055, 1, .94])
        self.assertGreater(box[3], .908)
        self.assertLess(box[3], .917)

    def test_real_small_badge_does_not_leave_footer(self):
        paths = list(Path('private/input').rglob('210346.jpg'))
        if not paths:
            self.skipTest('private source image unavailable')
        image = read_image(paths[0])
        box = trim_detached_footer(image, [0, .396875, .5013, .94])
        self.assertGreater(box[3], .87)
        self.assertLess(box[3], .91)

    def test_real_footer_close_to_fourth_formula_is_removed(self):
        paths = list(Path('private/input').rglob('210344.jpg'))
        if not paths:
            self.skipTest('private source image unavailable')
        box = trim_detached_footer(read_image(paths[0]), [0, .71675, .5063, .94])
        self.assertGreater(box[3], .916)
        self.assertLess(box[3], .9206)

    def test_answer_in_other_column_does_not_block_footer_trim(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source'
            source.mkdir()
            Image.new('RGB', (100, 100), 'white').save(source / 'page.jpg')
            data = {'questions': [{'page': 1, 'col': 0, 'number': 1,
                    'solution_regions': [{'page': 1, 'source': 'page.jpg',
                        'box': [0, .4, .5, .94], 'evidence': 'test'}],
                    'answer_region': [{'page': 1, 'source': 'page.jpg',
                        'box': [.8, .8, .9, .85]}], 'issues': []}]}
            manifest = root / 'ownership.json'
            manifest.write_text(json.dumps(data), encoding='utf8')
            with patch('v3.trim_solutions.trim_detached_footer', return_value=[0, .4, .5, .88]):
                result = trim(source, manifest, root / 'out')
            self.assertEqual(result['changed'], [[1, 1, 0]])

    def test_answer_inside_fragment_blocks_footer_trim(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source'
            source.mkdir()
            Image.new('RGB', (100, 100), 'white').save(source / 'page.jpg')
            data = {'questions': [{'page': 1, 'col': 0, 'number': 1,
                    'solution_regions': [{'page': 1, 'source': 'page.jpg',
                        'box': [0, .4, .5, .94], 'evidence': 'test'}],
                    'answer_region': [{'page': 1, 'source': 'page.jpg',
                        'box': [.3, .8, .4, .85]}], 'issues': []}]}
            manifest = root / 'ownership.json'
            manifest.write_text(json.dumps(data), encoding='utf8')
            self.assertEqual(trim(source, manifest, root / 'out')['changed'], [])

    def test_real_exam_opening_recovers_cross_column_answer(self):
        root = Path('private/v3')
        pages = list(Path('private/input').rglob('210336.jpg'))
        visual = root / 'v37-visual-399-435/results.json'
        ownership = root / 'v37-ownership-399-435/ownership.json'
        markers = root / 'marker-training-v3'
        if not pages or not visual.exists() or not ownership.exists() or not markers.exists():
            self.skipTest('private development material unavailable')
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'result'
            source = Path(json.loads(Path('tests/fixtures/quality_truth.json').read_text(encoding='utf8'))['sourceDirectory'])
            recover(source, markers, visual, ownership, output)
            data = json.loads((output / 'ownership.json').read_text(encoding='utf8'))
            q = next(q for q in data['questions'] if (q['page'], q['number']) == (408, 2))
            self.assertEqual(len(q['question_regions']), 1)
            self.assertEqual(len(q['solution_regions']), 1)
            self.assertEqual(q['answer'], 2)
            self.assertEqual(q['validation_status'], 'REVIEW')

    def test_real_clipped_header_remnant_removed(self):
        pages = list(Path('private/input').rglob('210353.jpg'))
        if not pages:
            self.skipTest('private source image unavailable')
        image = read_image(pages[0])
        box = trim_detached_top_speck(image, [.4677, .08, 1, .25325])
        self.assertGreater(box[1], .09)
        self.assertLess(box[1], .101)

    def test_real_exam_header_is_removed_from_first_solution_continuation(self):
        pages = list(Path('private/input').rglob('210306.jpg'))
        if not pages:
            self.skipTest('private source image unavailable')
        box = trim_exam_opening_header(read_image(pages[0]), [.5009, .08, 1, .541375], .313125)
        self.assertGreater(box[1], .24)
        self.assertLess(box[1], .26)

    def test_real_opening_header_before_second_question_continuation(self):
        pages = list(Path('private/input').rglob('210364.jpg'))
        if not pages:
            self.skipTest('private source image unavailable')
        box = trim_exam_opening_header(read_image(pages[0]), [.509, .08, 1, .388875], .325)
        self.assertGreater(box[1], .25)
        self.assertLess(box[1], .27)

    def test_no_full_page_header_keeps_leading_content(self):
        image = np.full((1000, 600, 3), 255, dtype=np.uint8)
        image[90:100, 350:520] = 0
        image[135:150, 350:520] = 0
        box = [.5, .08, 1, .4]
        self.assertEqual(trim_exam_opening_header(image, box, .3), box)

    def test_substantial_content_at_top_is_not_discarded(self):
        image = np.full((1000, 600, 3), 255, dtype=np.uint8)
        image[80:85, 200:350] = 0
        image[110:120, 200:350] = 0
        box = [0, .08, 1, .3]
        self.assertEqual(trim_detached_top_speck(image, box), box)


if __name__ == '__main__':
    unittest.main()
