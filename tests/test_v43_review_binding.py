"""Synthetic approval records only; these are not learning-bank approvals."""
import copy
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from PIL import Image, ImageDraw
from v3.review_binding import binding
from v3.export_reviewed_regions import export


class BoundExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=self.enterContext(tempfile.TemporaryDirectory());self.root=Path(self.tmp)
        self.source=self.root/'source';self.source.mkdir()
        im=Image.new('RGB',(200,200),'white');draw=ImageDraw.Draw(im)
        draw.text((20,20),'TEST ONLY',fill='black');draw.text((20,140),'SOLUTION TEST ONLY',fill='black');im.save(self.source/'page.png')
        def area(box):return dict(page=1,source='page.png',box=box,originalPixelBox=[round(x*200) for x in box])
        self.q=dict(page=1,col=0,number=1,answer=2,question_regions=[area([0,0,1,.5])],
            solution_regions=[area([0,.5,1,1])],answer_region=[dict(area([.8,.8,.9,.9]),value=2)],
            answerAudit=dict(acceptedValue=None),qualityWarnings=[dict(code='answer-glyph-disagreement')])
        self.decision=dict(exam='2025 round 3',status='REVIEWED_PASS',full_crop_validation='completed',
            page=1,number=1,printed_answer=2,subject='SYNTHETIC TEST ONLY')

    def bind(self):
        self.decision['extractionReview']=dict(fingerprint=binding(self.source,self.q)['fingerprint'],
            printedAnswer=self.decision['printed_answer'],sourceCompared=True,boundariesChecked=True,
            answerOwnershipChecked=True,reviewer='synthetic-test',resolutions=[])

    def resolve(self):
        self.decision['extractionReview']['resolutions']=[dict(code=c,outcome='source-verified',
            reason='SYNTHETIC fixture check; no real review') for c in ['answer-glyph-disagreement','answer-not-accepted']]

    def export(self):
        owner=self.root/'ownership.json';owner.write_text(json.dumps(dict(questions=[self.q])),encoding='utf8')
        rev=self.root/'review.json';rev.write_text(json.dumps(dict(items=[self.decision])),encoding='utf8')
        target=self.root/'TEST-ONLY.zip'
        export(self.source,owner,rev,target,2025,exam_round=3)
        with zipfile.ZipFile(target) as z:return json.loads(z.read('bank.json'))['questions'][0]

    def test_pass_flag_cannot_override_unresolved_answer(self):
        with self.assertRaisesRegex(ValueError,'missing, stale'):self.export()

    def test_changed_number_geometry_cannot_reuse_fragment_context_review(self):
        self.q['validation_evidence']=dict(numberBox=[.1,.1,.2,.2]);self.bind();self.resolve()
        self.q['validation_evidence']['numberBox'][1]=.15
        with self.assertRaisesRegex(ValueError,'missing, stale'):self.export()

    def test_bound_pass_still_requires_explicit_warning_resolution(self):
        self.bind()
        with self.assertRaisesRegex(ValueError,'unresolved audit'):self.export()

    def test_explicit_source_correction_retains_original_audit(self):
        self.decision['printed_answer']=3;self.bind();self.resolve()
        self.decision['extractionReview']['answerCorrection']=dict(**{'from':2,'to':3},reason='synthetic source check')
        q=self.export();self.assertEqual(q['answer']['ids'],[3])
        self.assertIsNone(q['sourceReviewAudit']['answerAudit']['acceptedValue'])
        self.assertEqual(q['sourceReviewAudit']['warningCodes'],['answer-glyph-disagreement','answer-not-accepted'])
        self.assertFalse(q['sourceReviewAudit']['automaticApproval'])

    def test_source_and_geometry_and_candidate_changes_invalidate_review(self):
        original=copy.deepcopy(self.q)
        for key in ('source','geometry','answer'):
            with self.subTest(key=key):
                self.q=copy.deepcopy(original);self.bind();self.resolve()
                if key=='source':Image.new('RGB',(200,200),'black').save(self.source/'page.png')
                if key=='geometry':self.q['question_regions'][0]['box'][3]=.4
                if key=='answer':self.q['answer']=1
                with self.assertRaisesRegex(ValueError,'missing, stale'):self.export()

    def test_missing_required_regions_cannot_be_resolved_by_a_note(self):
        for field in ('question_regions','solution_regions'):
            with self.subTest(field=field):
                old=self.q[field];self.q[field]=[];self.bind();self.resolve()
                with self.assertRaisesRegex(ValueError,'required .* image missing'):self.export()
                self.q[field]=old

    def test_explicit_absent_explanation_compatible_without_inventing_image(self):
        self.q['solution_regions']=[];self.q['explanationRequirement']='absent';self.bind();self.resolve()
        self.decision['extractionReview']['explanationAbsenceEvidence']='synthetic source explicitly has no explanation'
        q=self.export();self.assertEqual(q['explanations'],[]);self.assertFalse(q['sourceReviewAudit']['requiredExplanation'])

    def test_legacy_review_and_nonpass_record(self):
        self.decision['status']='REVIEW'
        with self.assertRaisesRegex(ValueError,'no reviewed'):self.export()
        self.decision['status']='REVIEWED_PASS';self.q.pop('answerAudit');self.q.pop('qualityWarnings')
        self.assertNotIn('sourceReviewAudit',self.export())

    def test_supported_candidate_still_needs_source_review(self):
        self.q['answerAudit']['acceptedValue']=2;self.q['qualityWarnings']=[]
        with self.assertRaisesRegex(ValueError,'missing, stale'):self.export()
        self.bind();self.assertEqual(self.export()['answer']['ids'],[2])

    def test_valid_file_with_blank_content_is_blocked_at_export(self):
        Image.new('RGB',(200,200),'white').save(self.source/'page.png')
        self.bind();self.resolve()
        with self.assertRaisesRegex(ValueError,'blank reviewed fragment'):self.export()
