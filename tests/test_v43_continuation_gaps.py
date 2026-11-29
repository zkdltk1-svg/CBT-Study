from v3.source_files import resolve_source
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from v3.continuation_gaps import GapAudit
from v3.link_unresolved import recover
from v3.check_continuation_regression import compare


def area(page, box):
    return dict(page=page, source=f'{page}.jpg', box=box)


class GapOwnershipGuards(unittest.TestCase):
    """Counterexamples to 'paste everything between two fragments'."""
    def setUp(self):
        self.q = dict(page=10, col=0, number=7,
            question_regions=[area(10, [0, .3, .5, .5])],
            solution_regions=[area(10, [0, .5, .5, .85]), area(11, [0, .08, .5, .3])],
            answer_region=[dict(area(11, [.4, .27, .45, .29]), value=2)])
        pages = {p:dict(index=p, file=f'{p}.jpg', regions=[], numbers=[]) for p in [10, 11]}
        self.audit = GapAudit(Path('.').resolve(), Path('.'), pages, [self.q])
        for p in pages:
            image = np.full((1000, 700, 3), 255, dtype=np.uint8)
            image[200:220, 400:600] = 0
            self.audit.images[p] = image
            self.audit.layouts[p] = dict(columns=2, gutter=.5)
            for name in ['explanation', 'subject-heading']:
                self.audit.hits[p, name] = []
        self.answers = self.enterContext(patch('v3.continuation_gaps.leading_answer_candidates', return_value=[]))
        # Only the asset-availability check is stubbed; the guards inspect their
        # own geometry and evidence. The real-data suite exercises detectors.
        self.enterContext(patch.object(Path, 'exists', return_value=True))

    def assert_blocked(self, reason):
        proposed, warnings = self.audit.propose(self.q)
        self.assertEqual(proposed, [])
        self.assertTrue(any(reason in w['reasons'] for w in warnings), warnings)
        self.assertTrue(all(w['page'] == 10 and w['column'] == 1 and w['box'] for w in warnings))

    def test_trimmed_previous_fragment_still_connects_by_reading_order(self):
        proposed, warnings = self.audit.propose(self.q)
        self.assertFalse(warnings)
        self.assertEqual(len(proposed), 1)
        self.assertEqual(proposed[0]['page'], 10)
        self.assertEqual(proposed[0]['box'][0], .5)

    def test_intervening_number_blocks_even_without_ownership_region(self):
        self.audit.pages[10]['numbers'] = [dict(number=8, col=1, box=[.55, .2, .58, .23])]
        self.assert_blocked('intervening-question')

    def test_question_before_terminal_answer_blocks_the_whole_bridge(self):
        self.audit.pages[11]['regions'] = [dict(number=8, col=0, numberBox=[.05, .15, .08, .18])]
        self.assert_blocked('intervening-question')

    def test_competing_owner_blocks_without_a_visual_number(self):
        self.audit.questions.append(dict(question_regions=[area(10, [.5,.15,1,.4])],
                                         solution_regions=[],answer_region=[]))
        self.assert_blocked('region-owned-by-another-question')

    def test_subject_heading_blocks(self):
        self.audit.hits[10, 'subject-heading'] = [[.55, .4, .95, .45]]
        self.assert_blocked('intervening-subject-heading')

    def test_subject_heading_before_terminal_answer_blocks(self):
        self.audit.hits[11, 'subject-heading'] = [[.05, .15, .45, .20]]
        self.assert_blocked('intervening-subject-heading')

    def test_unknown_layout_keeps_existing_regions_and_warns_at_source(self):
        self.audit.layouts[11]['columns'] = 1
        proposed, warnings = self.audit.propose(self.q)
        self.assertEqual(proposed, [])
        self.assertEqual(warnings[0]['page'], 11)
        self.assertIn('continuation-layout-or-source-not-auditable', warnings[0]['reasons'])

    def test_unexpected_explanation_marker_blocks(self):
        self.audit.hits[10, 'explanation'] = [[.55, .4, .57, .42]]
        self.assert_blocked('unexpected-explanation-start-marker')

    def test_even_weak_intervening_answer_requires_review(self):
        self.answers.return_value = [dict(value=None, score=.2, box=[.8,.4,.85,.42])]
        self.assert_blocked('intervening-answer-marker')

    def test_conflicting_terminal_anchors_require_review(self):
        self.q['answer_region'].append(dict(area(11,[.4,.25,.45,.26]),value=3))
        self.assert_blocked('missing-or-conflicting-terminal-answer-anchor')


class ReviewedContinuationRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.truth = json.loads(Path('tests/fixtures/continuation_truth.json').read_text(encoding='utf8'))
        cls.source = Path(cls.truth['sourceDirectory'])
        cls.markers = Path('private/v3/marker-training-v3')
        cls.base = Path('private/v3/v43-book-extractions')
        required = [resolve_source(cls.source, s) for s in cls.truth['sourceSha256']]
        required += [cls.base/c['folder']/'glyph/ownership.json' for c in cls.truth['cases']]
        required += [cls.base/c['folder']/'visual.json' for c in cls.truth['cases']]
        required += [cls.markers/'subject-heading.png']
        missing = sorted({p.as_posix() for p in required if not p.exists()})
        if missing:
            raise unittest.SkipTest('missing private regression inputs: ' + ', '.join(missing))
        for filename, expected in cls.truth['sourceSha256'].items():
            actual = hashlib.sha256((resolve_source(cls.source, filename)).read_bytes()).hexdigest()
            if actual != expected:
                raise AssertionError(f'source hash changed: {filename}')
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.results = {}
        for folder in sorted({c['folder'] for c in cls.truth['cases']}):
            output = Path(cls.tmp.name)/folder
            recover(cls.source, cls.markers, cls.base/folder/'visual.json',
                    cls.base/folder/'glyph/ownership.json', output)
            cls.results[folder] = json.loads((output/'ownership.json').read_text(encoding='utf8'))

    def test_reviewed_content_and_order_and_no_foreign_ink(self):
        for case in self.truth['cases']:
            with self.subTest(case=case['id']):
                q = next(q for q in self.results[case['folder']]['questions'] if q['number'] == case['number'])
                self.assertEqual(compare(case, q['solution_regions'], self.source), [])
                self.assertEqual(q['answer'], case['answer'])
                self.assertEqual(q['validation_status'], 'REVIEW')
                self.assertFalse(q.get('continuationWarnings'))

    def test_reference_detects_real_historical_omissions(self):
        for case in self.truth['cases'][:4]:
            with self.subTest(case=case['id']):
                path = self.base/case['folder']/'overlap/ownership.json'
                q = next(q for q in json.loads(path.read_text(encoding='utf8'))['questions']
                         if q['number'] == case['number'])
                self.assertIn('fragment-count-or-source-order', compare(case,q['solution_regions'],self.source))

    def test_reference_rejects_swapped_columns_and_footer_inclusion(self):
        case = self.truth['cases'][3]
        bad = copy.deepcopy(case['expected'])
        bad[0], bad[1] = bad[1], bad[0]
        self.assertTrue(compare(case,bad,self.source))
        bad = copy.deepcopy(case['expected'])
        bad[1]['box'][3] = .95
        self.assertIn('foreign-content-at-page-225',compare(case,bad,self.source))

    def test_reapplication_does_not_duplicate_or_reorder_fragments(self):
        for folder, previous in self.results.items():
            with self.subTest(folder=folder):
                output = Path(self.tmp.name)/(folder+'-again')
                recover(self.source,self.markers,self.base/folder/'visual.json',
                        Path(self.tmp.name)/folder/'ownership.json',output)
                current = json.loads((output/'ownership.json').read_text(encoding='utf8'))
                self.assertEqual([q['solution_regions'] for q in previous['questions']],
                                 [q['solution_regions'] for q in current['questions']])


if __name__ == '__main__':
    unittest.main()
