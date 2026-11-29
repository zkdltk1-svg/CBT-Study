"""Boundary counterexamples; synthetic geometry is not printed-answer accuracy."""
import copy
import unittest
from unittest.mock import patch
import numpy as np

from v3.terminal_recovery import recover_terminal
from v3.separate_overlap import complete_marker_top
from v3.trim_solutions import trim_exam_opening_header


class TerminalBoundaryTests(unittest.TestCase):
    def setUp(self):
        from pathlib import Path
        from types import SimpleNamespace
        self.q = dict(page=1, number=7, source_pages=[1], answer=None, answer_region=[],
            question_regions=[dict(page=1, source='a', box=[.5,.2,1,.4])],
            solution_regions=[dict(page=1, source='a', box=[.5,.4,1,.7])])
        self.audit = SimpleNamespace(markers=Path('unused'), questions=[self.q],
            pages={1:dict(numbers=[]), 2:dict(file='b',numbers=[dict(col=0,box=[.1,.4,.15,.42])])},
            slot=lambda a:3, info=lambda p:dict(columns=2,gutter=.5),
            image=lambda p:np.full((1000,800,3),255,dtype='uint8'),
            labels=lambda p,n:[], strong_opening=lambda *args:[])
        evidence=dict(value=2,registeredInterior=dict(value=2,score=.96,margin=.4))
        self.native=SimpleNamespace(templates=[1,2,3,4],classify=lambda a:copy.deepcopy(evidence))
        self.hits=[dict(box=[.42,.3,.44,.32],value=4,score=.5)]
        self.enterContext(patch('v3.visual.read_gray',return_value=np.zeros((10,10),dtype='uint8')))
        self.enterContext(patch('v3.quality_audit.label_score',return_value=.95))
        self.enterContext(patch('v3.terminal_recovery.leading_answer_candidates',side_effect=lambda *args:self.hits))
        self.enterContext(patch('v3.terminal_recovery.trim_detached_footer',side_effect=lambda im,b:b))
        self.enterContext(patch('v3.terminal_recovery.trim_detached_top_speck',side_effect=lambda im,b:b))

    def unchanged(self):
        before=copy.deepcopy(self.q)
        self.assertFalse(recover_terminal(self.audit,self.q,self.native))
        for key in ('question_regions','solution_regions','answer_region','answer','source_pages'):
            self.assertEqual(self.q[key],before[key])

    def test_supported_terminal_preserves_old_candidate_and_restores_tail(self):
        self.q['answer_region']=[dict(page=1,source='a',box=[.6,.65,.62,.67],value=3)]
        self.assertTrue(recover_terminal(self.audit,self.q,self.native))
        self.assertEqual(self.q['answer'],2)
        self.assertEqual([a['page'] for a in self.q['solution_regions']],[1,2])
        self.assertGreater(self.q['solution_regions'][0]['box'][3],.9)
        self.assertLess(self.q['solution_regions'][1]['box'][3],.4)
        self.assertEqual(self.q['recoveryHistory'][0]['beforeAnswers'][0]['value'],3)
        self.assertEqual(self.q['terminalRecoveryAttempt']['status'],'REVIEW')

    def test_answer_beyond_next_number_is_not_adopted(self):
        self.hits[0]['box']=[.42,.41,.44,.43];self.unchanged()
        self.assertFalse(self.q['terminalRecoveryAttempt']['candidates'][0]['supported'])

    def test_answer_in_wrong_column_is_not_adopted(self):
        self.hits[0]['box']=[.85,.3,.87,.32];self.unchanged()

    def test_unbounded_next_column_is_not_searched(self):
        self.audit.pages[2]['numbers']=[];self.unchanged()

    def test_next_question_in_current_tail_blocks_extension(self):
        self.audit.pages[1]['numbers']=[dict(col=1,box=[.6,.8,.65,.82])];self.unchanged()

    def test_subject_heading_in_next_column_blocks_extension(self):
        self.audit.labels=lambda p,n:[[0,.2,.5,.23]] if p==2 else [];self.unchanged()

    def test_subject_heading_in_current_tail_blocks_extension(self):
        self.audit.labels=lambda p,n:[[.5,.8,1,.83]] if p==1 else [];self.unchanged()

    def test_new_explanation_badge_blocks_extension(self):
        self.audit.strong_opening=lambda *args:[[.1,.2,.2,.23]];self.unchanged()

    def test_other_owner_in_leading_column_blocks_extension(self):
        self.audit.questions.append(dict(question_regions=[dict(page=2,box=[0,.1,.5,.2])],solution_regions=[]))
        self.unchanged()

    def test_other_owner_in_current_tail_blocks_extension(self):
        self.audit.questions.append(dict(question_regions=[dict(page=1,box=[.5,.8,1,.9])],solution_regions=[]))
        self.unchanged()

    def test_conflicting_supported_answers_are_preserved_as_candidates(self):
        self.hits.append(dict(box=[.42,.35,.44,.37],value=1,score=.6));self.unchanged()
        self.assertEqual(len(self.q['terminalRecoveryAttempt']['candidates']),2)

    def test_disagreeing_digit_evidence_does_not_recover(self):
        self.native.classify=lambda a:dict(value=3,registeredInterior=dict(value=2,score=.96,margin=.4))
        self.unchanged()

    def test_existing_supported_terminal_is_not_extended(self):
        self.q['answer_region']=[dict(page=1,source='a',box=[.92,.6,.94,.62],value=2)]
        self.unchanged()


class MarkerBoundaryTests(unittest.TestCase):
    def test_isolated_cut_marker_is_completed_but_body_line_is_not(self):
        im=np.full((1000,800,3),255,dtype='uint8')
        im[180:195,83:99]=0
        box=[0,.185,.45,.5];number=[.1,.2,.13,.23]
        self.assertLess(complete_marker_top(im,box,number,.19875),.18)
        im[180:195,60:125]=0
        self.assertEqual(complete_marker_top(im,box,number,.19875),.185)

    def test_blank_band_is_not_extended(self):
        im=np.full((1000,800,3),255,dtype='uint8')
        self.assertEqual(complete_marker_top(im,[0,.185,.45,.5],[.1,.2,.13,.23],.19875),.185)


class OpeningHeaderBoundaryTests(unittest.TestCase):
    def test_pale_full_width_banner_and_detached_form_allow_trim(self):
        image = np.full((1000, 600, 3), 255, dtype='uint8')
        image[80:120, 20:580] = 204  # Printed banner across both columns.
        image[130:218, 325:565] = 100  # Registration form.
        image[255:300, 360:555] = 75  # Right-column explanation.
        box = [.5,.08,1,.4]
        self.assertEqual(trim_exam_opening_header(image, box, .32),box)
        result = trim_exam_opening_header(image, box, .32, pale_banner=True)
        self.assertGreater(result[1],.218)
        self.assertLessEqual(result[1],.255)

    def test_pale_one_column_diagram_and_gap_are_kept(self):
        image = np.full((1000, 600, 3), 255, dtype='uint8')
        image[80:120, 325:555] = 204
        image[130:218, 325:565] = 100
        image[255:300, 360:555] = 75
        box = [.5,.08,1,.4]
        self.assertEqual(trim_exam_opening_header(image,box,.32,pale_banner=True),box)


class ActualDevelopmentEvidenceTests(unittest.TestCase):
    def setUp(self):
        import json
        from pathlib import Path
        from v3.source_files import resolve_source
        self.truth=json.loads(Path('tests/fixtures/additional_warning_truth.json').read_text(encoding='utf8'))
        self.source=Path(self.truth['sourceDirectory'])
        self.markers=Path('private/v3/marker-training-v3')
        missing=[n for n in self.truth['sourceSha256'] if not resolve_source(self.source,n).exists()]
        if missing or not (self.markers/'manifest.json').exists():
            self.skipTest('private original/training evidence unavailable: '+','.join(missing))

    def test_printed_original_digits_after_ring_alignment(self):
        from v3.answer_strokes import NativeStrokes
        native=NativeStrokes(self.source,self.markers)
        for item in self.truth['printedEvidence']:
            with self.subTest(folder=item['folder'],number=item['number']):
                result=native.classify(item['answer'])
                self.assertEqual(result['value'],item['printedAnswer'])
                self.assertEqual(result['registeredInterior']['value'],item['printedAnswer'])
                self.assertGreaterEqual(result['registeredInterior']['score'],.8)
                self.assertGreaterEqual(result['registeredInterior']['margin'],.12)
                self.assertFalse(result['registeredInterior']['independentEvidence'])

    def test_source_comparator_catches_missing_fragment_and_reversed_order(self):
        from v3.check_quality_regression import compare_regions
        case=next(c for c in self.truth['cases'] if c['folder']=='11-2022-round-2' and c['number']==39)
        self.assertEqual(compare_regions(case,case['expectedRegions'],self.source),[])
        errors=compare_regions(case,case['expectedRegions'][:-1],self.source)
        self.assertTrue(any(e.startswith('missing-source-ink:') for e in errors))
        self.assertIn('fragment-order',compare_regions(case,list(reversed(case['expectedRegions'])),self.source))

    def test_source_comparator_catches_foreign_next_question(self):
        from v3.check_quality_regression import compare_regions
        case=next(c for c in self.truth['cases'] if c['folder']=='16-2020-round-1-2-combined' and c['number']==58)
        areas=copy.deepcopy(case['expectedRegions'])
        areas[-1]['box']=[0,.185,.4615,.4]
        self.assertIn('foreign-content:210441.jpg',compare_regions(case,areas,self.source))


if __name__=='__main__':unittest.main()
