import json
import tempfile
import unittest
from pathlib import Path

from v3.refine_glyph import refine
from v3.link_unresolved import recover
from v3.separate_overlap import separate
from v3.recover_questions import recover as recover_questions


class ActualImageRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path('private/v3')
        pages = list(Path('private/input').rglob('210338.jpg'))
        self.visual = self.root / 'v37-visual-399-435/results.json'
        self.original = self.root / 'v40c-final/ownership.json'
        self.markers = self.root / 'marker-training-v3'
        if not pages or not self.visual.exists() or not self.original.exists():
            self.skipTest('private development data unavailable')
        self.source = Path(json.loads(Path('tests/fixtures/quality_truth.json').read_text(encoding='utf8'))['sourceDirectory'])

    def test_actual_ambiguous_glyphs_and_unresolved_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            changes = refine(self.source, self.markers, self.original, root/'glyph')
            self.assertIn([414, 20, 2, 3], changes['changed'])
            self.assertIn([434, 79, 3, 2], changes['changed'])
            links = recover(self.source, self.markers, self.visual, root/'glyph/ownership.json', root/'links')
            self.assertIn([421, 39, 422, 0], links['changed'])
            self.assertIn([430, 66, 430, 1], links['changed'])
            data = json.loads((root/'links/ownership.json').read_text(encoding='utf8'))
            for page, number, answer in [(421, 39, 3), (430, 66, 2)]:
                q = next(q for q in data['questions'] if (q['page'],q['number']) == (page,number))
                self.assertEqual(q['answer'], answer)
                self.assertEqual(q['validation_status'], 'REVIEW')

    def test_actual_adjacent_answer_and_question_are_separated(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/'out'
            result = separate(self.source, self.original, output)
            self.assertIn([410, 9, 10], result['changed'])
            data = json.loads((output/'ownership.json').read_text(encoding='utf8'))
            q9 = next(q for q in data['questions'] if (q['page'],q['number']) == (410,9))
            q10 = next(q for q in data['questions'] if (q['page'],q['number']) == (410,10))
            self.assertEqual(len(q9['solution_regions']), 2)
            self.assertEqual(len(q10['question_regions']), 2)
            self.assertEqual(q9['solution_regions'][-1]['kind'], 'answer')
            self.assertEqual(q10['validation_status'], 'REVIEW')

    def test_binarization_consensus_corrects_ambiguous_glyph(self):
        old = self.root/'v41-holdout31-trim/ownership.json'
        if not old.exists():
            self.skipTest('private development sample unavailable')
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/'result'
            changes = refine(self.source, self.markers, old, output)
            self.assertIn([456, 56, 2, 3], changes['changed'])
            self.assertIn([457, 59, 3, 2], changes['changed'])
            data = json.loads((output/'ownership.json').read_text(encoding='utf8'))
            q = next(q for q in data['questions'] if (q['page'],q['number']) == (456,56))
            self.assertEqual(q['validation_status'], 'REVIEW')
            self.assertEqual(len(q['answer_region'][0]['interiorComparison']['binaryVotes']), 2)

    def test_actual_overlap_after_page_transition_is_separated(self):
        ownership = self.root/'v43-book-extractions/14-2021-round-2/overlap/ownership.json'
        if not ownership.exists():
            self.skipTest('private cross-page development sample unavailable')
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/'out'
            result = separate(self.source, ownership, output)
            self.assertIn([451, 46, 47], result['changed'])
            data = json.loads((output/'ownership.json').read_text(encoding='utf8'))
            q46 = next(q for q in data['questions'] if (q['page'], q['number']) == (451, 46))
            q47 = next(q for q in data['questions'] if (q['page'], q['number']) == (452, 47))
            self.assertEqual(q46['solution_regions'][-1]['kind'], 'answer')
            self.assertEqual(len(q47['question_regions']), 2)
            self.assertEqual(q47['validation_status'], 'REVIEW')

    def test_actual_edge_only_continuation_requires_review(self):
        ownership = self.root/'v43-resume-r4-trim/ownership.json'
        if not ownership.exists():
            self.skipTest('private continuation sample unavailable')
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/'out'
            result = separate(self.source, ownership, output)
            self.assertIn((483, 58), [(a['page'], a['number']) for a in result['edgeOnlyCandidates']])
            data = json.loads((output/'ownership.json').read_text(encoding='utf8'))
            q58 = next(q for q in data['questions'] if (q['page'], q['number']) == (483, 58))
            q41 = next(q for q in data['questions'] if (q['page'], q['number']) == (478, 41))
            self.assertEqual(len(q58['question_regions']), 1)
            self.assertEqual(len(q41['question_regions']), 2)
            self.assertEqual(q58['validation_status'], 'REVIEW')

    def test_question_before_wide_explanation_is_recovered(self):
        visual = self.root/'v39c-holdout-visual/results.json'
        ownership = self.root/'v41-holdout31-ownership/ownership.json'
        if not visual.exists() or not ownership.exists():
            self.skipTest('private development sample unavailable')
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/'result'
            recover_questions(self.source, self.markers, visual, ownership, output)
            data = json.loads((output/'ownership.json').read_text(encoding='utf8'))
            q = next(q for q in data['questions'] if (q['page'],q['number']) == (454,54))
            self.assertEqual(len(q['question_regions']), 1)
            self.assertEqual(q['answer'], 4)
            self.assertEqual(q['validation_status'], 'REVIEW')

    def test_actual_page_continuation_keeps_intermediate_column(self):
        base = self.root/'v43-book-extractions/12-2022-round-4'
        visual, ownership = base/'visual.json', base/'overlap/ownership.json'
        if not visual.exists() or not ownership.exists():
            self.skipTest('private page-continuation sample unavailable')
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/'out'
            result = recover(self.source, self.markers, visual, ownership, output)
            self.assertIn([386, 26, 387, 0], result['changed'])
            data = json.loads((output/'ownership.json').read_text(encoding='utf8'))
            q = next(q for q in data['questions'] if (q['page'], q['number']) == (386, 26))
            self.assertEqual([r['page'] for r in q['solution_regions']], [386, 387, 387])
            self.assertLess(q['solution_regions'][1]['box'][0], q['solution_regions'][2]['box'][0])
            self.assertEqual(q['validation_status'], 'REVIEW')

    def test_solution_start_on_next_page_has_printed_marker(self):
        base = self.root/'v43-book-extractions/02-2025-round-2'
        visual, ownership = base/'visual.json', base/'overlap/ownership.json'
        if not visual.exists() or not ownership.exists():
            self.skipTest('private next-page explanation sample unavailable')
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/'out'
            result = recover(self.source, self.markers, visual, ownership, output)
            self.assertIn([113, 43, 114, 0], result['changed'])
            data = json.loads((output/'ownership.json').read_text(encoding='utf8'))
            q = next(q for q in data['questions'] if (q['page'], q['number']) == (113, 43))
            self.assertEqual(q['answer'], 1)
            self.assertEqual([r['page'] for r in q['solution_regions']], [114])
            self.assertEqual(q['validation_status'], 'REVIEW')

    def test_full_right_column_before_next_page_is_not_omitted(self):
        base = self.root/'v43-book-extractions/02-2025-round-2'
        visual, ownership = base/'visual.json', base/'overlap/ownership.json'
        if not visual.exists() or not ownership.exists():
            self.skipTest('private intermediate column sample unavailable')
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)/'out'
            result = recover(self.source, self.markers, visual, ownership, output)
            self.assertIn([120, 63, 120, 1], result['changed'])
            data = json.loads((output/'ownership.json').read_text(encoding='utf8'))
            q = next(q for q in data['questions'] if (q['page'], q['number']) == (120, 63))
            self.assertEqual([r['page'] for r in q['solution_regions']], [120, 120, 121])
            self.assertGreater(q['solution_regions'][1]['box'][0], .35)
            self.assertEqual(q['validation_status'], 'REVIEW')


if __name__ == '__main__':
    unittest.main()
