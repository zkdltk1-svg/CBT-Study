from v3.source_files import resolve_source
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image,ImageDraw

from v3.candidate_integrity import inspect_manifest,inspect_image
from v3.check_quality_regression import compare_regions
from v3.number_audit import inspect_numbers,retry
from v3.quality_audit import run
from v3.separate_overlap import separate


def region(box,kind='explanation'):
    return dict(page=1,source='1.png',box=box,kind=kind,evidence='synthetic-counterexample')


class AnswerCounterexamples(unittest.TestCase):
    def setUp(self):
        self.tmp=self.enterContext(tempfile.TemporaryDirectory());self.root=Path(self.tmp)
        self.source=self.root/'source';self.source.mkdir()
        Image.new('RGB',(700,1000),'white').save(self.source/'1.png')
        self.pages=dict(pages=[dict(index=1,file='1.png',numbers=[],regions=[])])
        self.q=dict(page=1,col=0,number=1,source='1.png',question_regions=[region([0,.2,.5,.4],'question-and-choices')],
            solution_regions=[region([0,.4,.5,.8])],answer_region=[dict(region([.42,.7,.45,.72]),value=2,score=.72,margin=.01)],
            validation_evidence=dict(numberBox=[.05,.2,.08,.23]),issues=[],answer=2,source_pages=[1])
        self.data=dict(questions=[self.q])
        self.enterContext(patch('v3.quality_audit.read_gray',return_value=np.ones((18,18),dtype='uint8')))
        self.enterContext(patch('v3.quality_audit.label_score',return_value=.9))
        self.enterContext(patch('v3.continuation_gaps.layout',return_value=dict(columns=2,gutter=.5)))
        self.enterContext(patch('v3.continuation_gaps.GapAudit.labels',return_value=[]))
        self.result=dict(value=3,score=.70,margin=.16,scores=[.1,.54,.7,0],
                         binaryVotes=[dict(value=3,score=.99,margin=.9)]*2)
        self.classifier=self.enterContext(patch('v3.quality_audit.classify',return_value=self.result))

    def execute(self):
        visual=self.root/'visual.json';visual.write_text(json.dumps(self.pages),encoding='utf8')
        ownership=self.root/'input.json';ownership.write_text(json.dumps(self.data),encoding='utf8')
        run(self.source,self.root,visual,ownership,self.root/'out')
        return json.loads((self.root/'out/ownership.json').read_text(encoding='utf8'))['questions'][0]

    def test_binary_agreement_does_not_resolve_conflicting_gray_evidence(self):
        q=self.execute()
        self.assertEqual(q['answer'],2)
        self.assertIsNone(q['answerAudit']['acceptedValue'])
        self.assertEqual(q['answerAudit']['candidates'][0]['interior']['value'],3)
        self.assertIn('answer-glyph-disagreement',[w['code'] for w in q['qualityWarnings']])

    def test_native_result_cannot_override_conflicting_interior_digit(self):
        with patch('v3.quality_audit.NativeStrokes.classify',return_value=dict(value=2,score=.99,margin=.8)):
            q=self.execute()
        self.assertIsNone(q['answerAudit']['acceptedValue'])
        self.assertIn('answer-glyph-disagreement',[w['code'] for w in q['qualityWarnings']])

    def test_native_digits_do_not_bypass_weak_answer_label(self):
        with patch('v3.quality_audit.label_score',return_value=.4),patch('v3.quality_audit.NativeStrokes.classify') as native:
            q=self.execute()
        native.assert_not_called()
        self.assertIsNone(q['answerAudit']['acceptedValue'])
        self.assertIn('answer-label-or-position-ambiguous',[w['code'] for w in q['qualityWarnings']])

    def test_strong_glyph_cannot_cross_another_question_start(self):
        self.result.update(score=.9,margin=.3)
        other=copy.deepcopy(self.q);other['number']=2
        other['validation_evidence']['numberBox']=[.05,.6,.08,.63]
        other['question_regions']=[region([0,.6,.5,.65],'question-and-choices')]
        other['solution_regions']=[];other['answer_region']=[]
        self.data['questions'].append(other)
        q=self.execute()
        self.assertEqual(q['answer'],2)
        self.assertIsNone(q['answerAudit']['acceptedValue'])
        self.assertIn('answer-ownership-unresolved',[w['code'] for w in q['qualityWarnings']])

    def test_question_answer_overlap_is_reported_without_erasing_source(self):
        self.q['question_regions'][0]['box'][3]=.75
        q=self.execute()
        self.assertEqual(q['question_regions'],self.q['question_regions'])
        self.assertIn('printed-answer-in-question-image',[w['code'] for w in q['qualityWarnings']])

    def test_missing_solution_is_not_assumed_to_be_intentionally_absent(self):
        self.q['solution_regions']=[]
        q=self.execute()
        warning=next(w for w in q['qualityWarnings'] if w['code']=='solution-image-not-generated')
        self.assertIn('absence-not-established',warning['reason'])

    def test_heading_like_body_is_not_removed_without_a_terminal_answer(self):
        with Image.open(self.source/'1.png') as image:
            ImageDraw.Draw(image).rectangle((35,500,100,549),fill='black')
            image.save(self.source/'1.png')
        with patch('v3.continuation_gaps.GapAudit.labels',return_value=[[.05,.5,.4,.55]]):
            q=self.execute()
        self.assertEqual(q['solution_regions'][0]['box'],self.q['solution_regions'][0]['box'])
        self.assertIn('subject-heading-in-solution',[w['code'] for w in q['qualityWarnings']])

    def test_heading_match_without_subject_badge_preserves_normal_body(self):
        with patch('v3.continuation_gaps.GapAudit.labels',return_value=[[.05,.5,.4,.55]]):
            q=self.execute()
        self.assertEqual(q['solution_regions'][0]['box'],self.q['solution_regions'][0]['box'])
        self.assertNotIn('subject-heading-in-solution',[w['code'] for w in q['qualityWarnings']])
        self.assertEqual(q['qualityNotes'][0]['code'],'heading-match-without-printed-subject-badge')


class NumberCounterexamples(unittest.TestCase):
    def test_missing_duplicate_and_inversion_are_different(self):
        pages=[dict(index=1,file='1.png',numbers=[dict(number=n,col=0,box=[.05,y,.08,y+.02])
               for n,y in [(1,.1),(3,.3),(3,.5),(2,.7)]])]
        result=inspect_numbers(pages,[1,2,3,4])
        self.assertEqual(result['missing'],[4]);self.assertEqual(result['duplicates'][0]['number'],3)
        self.assertEqual(len(result['orderAnomalies']),1)

    def retry_case(self,hits):
        pages=[dict(index=1,file='1.png',numbers=[dict(number=n,col=0,box=[.05,y,.08,y+.02])
               for n,y in [(1,.1),(3,.8)]],regions=[],sequenceFindings=[])]
        with patch('v3.number_audit.load_templates',return_value={}),patch.object(Path,'exists',return_value=True),\
             patch('v3.number_audit.read_image',return_value=np.full((1000,700,3),255,dtype='uint8')),\
             patch('v3.number_audit.layout',return_value=dict(columns=2,gutter=.5)),\
             patch('v3.number_audit.detect_numbers',return_value=hits):
            return retry(Path('.').resolve(),Path('.'),Path('.'),pages,
                         dict(numberRangePrinted='1-3',startIndex=1,endBeforeNextHeading=1))

    def test_expected_number_without_visual_evidence_stays_missing(self):
        pages,result=self.retry_case([])
        self.assertEqual(result['after']['missing'],[2])
        self.assertEqual([n['number'] for n in pages[0]['numbers']],[1,3])
        self.assertEqual(result['warnings'][0]['stage'],'number-detection')
        self.assertTrue(result['warnings'][0]['locations'])

    def test_right_number_outside_neighbour_window_is_rejected(self):
        hit=dict(number=2,col=0,box=[.05,.9,.08,.93],glyphs=[dict(margin=.1,error=.1)]*2)
        _,result=self.retry_case([hit])
        self.assertEqual(result['after']['missing'],[2])

    def test_only_one_glyph_cannot_be_filled_from_expected_sequence(self):
        hit=dict(number=2,col=0,box=[.05,.5,.08,.53],glyphs=[dict(margin=.1,error=.1)])
        _,result=self.retry_case([hit])
        self.assertEqual(result['after']['missing'],[2])


class ArtifactCounterexamples(unittest.TestCase):
    def test_missing_corrupt_blank_and_ungenerated_are_separate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            Image.new('RGB',(100,100),'white').save(root/'blank.png')
            (root/'broken.png').write_bytes(b'broken image')
            entries=[dict(path=name,sha256=hashlib.sha256((root/name).read_bytes()).hexdigest() if (root/name).exists() else '')
                     for name in ['missing.png','broken.png','blank.png']]
            payload=dict(questions=[dict(questionImages=entries,solutionImages=[])])
            result=inspect_manifest(root,payload)
            self.assertEqual(set(result['warningCounts']),{'image-file-missing','image-decode-failed','blank-image','solution-image-not-generated'})
            self.assertFalse(result['contentApproval'])

    def test_nonblank_diagram_is_only_screened_not_approved(self):
        image=Image.new('RGB',(500,600),'white');draw=ImageDraw.Draw(image)
        for y in range(50,550,60):draw.rectangle((30,y,470,y+20),outline='black',width=2)
        result=inspect_image(image)
        self.assertFalse(result['warnings'])
        self.assertIn('semantics not verified',result['meaning'])


class ActualQualityRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.truth=json.loads(Path('tests/fixtures/quality_truth.json').read_text(encoding='utf8'))
        cls.source=Path(cls.truth['sourceDirectory']);cls.markers=Path('private/v3/marker-training-v3')
        cls.base=Path('private/v3/v43-book-extractions')
        required=[resolve_source(cls.source, name) for name in cls.truth['sourceSha256']]
        required += [cls.base/c['folder']/f for c in cls.truth['cases'] for f in ['visual.json','overlap/ownership.json']]
        required += [cls.markers/'answer-label.png']
        missing=sorted({p.as_posix() for p in required if not p.exists()})
        if missing:raise unittest.SkipTest('missing real regression data: '+', '.join(missing))
        for name,expected in cls.truth['sourceSha256'].items():
            if hashlib.sha256((resolve_source(cls.source, name)).read_bytes()).hexdigest()!=expected:
                raise AssertionError('source hash changed: '+name)
        cls.tmp=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.tmp.cleanup);cls.results={}
        for folder in {c['folder'] for c in cls.truth['cases']}:
            out=Path(cls.tmp.name)/folder
            separate(cls.source,cls.base/folder/'overlap/ownership.json',out/'overlap')
            run(cls.source,cls.markers,cls.base/folder/'visual.json',out/'overlap/ownership.json',out/'quality')
            cls.results[folder]=json.loads((out/'quality/ownership.json').read_text(encoding='utf8'))

    def test_reviewed_content_and_concrete_answer_outcomes(self):
        for case in self.truth['cases']:
            with self.subTest(folder=case['folder'],number=case['number']):
                q=next(q for q in self.results[case['folder']]['questions'] if q['number']==case['number'])
                self.assertEqual(compare_regions(case,q['solution_regions'],self.source),[])
                if case['answerOutcome']=='warning':
                    self.assertIsNone(q['answerAudit']['acceptedValue'])
                    self.assertIn('answer-glyph-disagreement',[w['code'] for w in q['qualityWarnings']])
                else:self.assertEqual(q['answer'],case['printedAnswer'])
                if case.get('requireAcceptedAnswer'):
                    self.assertEqual(q['answerAudit']['acceptedValue'],case['printedAnswer'])

    def test_stored_failure_is_detected_by_source_reference(self):
        for case in self.truth['cases']:
            if case['number'] not in (53,67,72,20):continue
            with self.subTest(case=case['number']):
                data=json.loads((self.base/case['folder']/'overlap/ownership.json').read_text(encoding='utf8'))
                q=next(q for q in data['questions'] if q['number']==case['number'])
                self.assertTrue(compare_regions(case,q['solution_regions'],self.source))

    def test_rejected_star_and_previous_glyph_remain_inspectable(self):
        q=next(q for q in self.results['03-2025-round-3']['questions'] if q['number']==67)
        evidence=q['answerAudit']['candidates']
        self.assertEqual([e['candidate']['value'] for e in evidence],[3,4])
        self.assertEqual(evidence[1]['decision'],'rejected-mark-without-answer-glyph')
        self.assertEqual(q['answer'],2)
        self.assertEqual(q['validation_status'],'REVIEW')


class ActualNumberRetryRegression(unittest.TestCase):
    def test_only_source_supported_missing_numbers_are_recovered(self):
        truth=json.loads(Path('tests/fixtures/number_retry_truth.json').read_text(encoding='utf8'))
        paths={key:Path(truth[key]) for key in ['source','catalog','scan','markers','templates']}
        required=[paths['catalog'],paths['scan']/'scan.json',paths['templates']/'manifest.json']
        missing=[p.as_posix() for p in required if not p.exists()]
        if missing:self.skipTest('missing real retry inputs: '+', '.join(missing))
        exams=json.loads(paths['catalog'].read_text(encoding='utf8'))['exams']
        all_pages=[]
        for exam in exams:
            pages=[]
            for n in range(exam['startIndex'],exam['endBeforeNextHeading']+1):
                path=paths['scan']/'pages'/f'{n:05}.json'
                if not path.exists():self.skipTest('missing real retry input: '+path.as_posix())
                p=json.loads(path.read_text(encoding='utf8'))
                source=resolve_source(paths['source'],p['source'])
                # Number inventory uses saved empty-page observations; only a
                # numbered/region page or retry window needs original pixels.
                if not source.exists() and (p['numbers'] or p['regions']):self.skipTest('missing real retry source: '+source.as_posix())
                pages.append(dict(index=n,file=p['source'],numbers=p['numbers'],regions=p['regions'],sequenceFindings=p['sequenceFindings']))
            all_pages.append(pages)
        for filename,digest in truth['sourceSha256'].items():
            self.assertEqual(hashlib.sha256(resolve_source(paths['source'],filename).read_bytes()).hexdigest(),digest)
        recovered=[];before=after=0
        for sitting,(exam,pages) in enumerate(zip(exams,all_pages),1):
            _,report=retry(paths['source'],paths['markers'],paths['templates'],pages,exam)
            before+=len(report['before']['missing']);after+=len(report['after']['missing'])
            for event in report['history']:
                if event['outcome']=='recovered-visual-number':
                    hit=event['candidates'][0]
                    recovered.append(dict(sitting=sitting,number=event['number'],page=hit['page'],source=hit['source']))
                else:
                    warning=next(w for w in report['warnings'] if w.get('number')==event['number'])
                    self.assertIn('expectedSpan',warning)
                    self.assertTrue(warning['reason'])
        self.assertEqual(before,truth['missingBefore']);self.assertEqual(after,truth['missingAfter'])
        self.assertEqual(recovered,truth['recovered'])


if __name__=='__main__':unittest.main()
