import copy
import json
from pathlib import Path
import tempfile
import unittest
from bank import checks,question
from v2.engines import native_usable,WindowsOCR
from v2.extract import extract_page
from v2.profiles import create_profile,improve,validate_profile
from v2.quality import validate,validate_book
from v2.store import Store
from v2.ollama_local import LocalAI


def row(text,y,x=.1,right=.9):return dict(text=text,box=[x,y,right,y+.015],engine='windows-ko')


class Safety(unittest.TestCase):
    def profile(self):return create_profile('abc','전기 실기',[dict(page=1,columns=1,pdfType='scan',tiles=[1]*16,signature='x')])
    def q(self):
        q=question(1,[1,[.1,.1,.9,.4]],dict(certificate='test',year='2022',round='1회',subject='a'))
        q['solutions']=[[1,[.1,.4,.9,.8]]];q['answer']=dict(kind='single',ids=[2],page=1)
        q['provenance']=dict(engine='windows-ko',answerEvidence=[dict(value=2)],choicesObserved=[1,2,3,4],profileVersion=1)
        return q

    def test_watermark_does_not_qualify_as_native(self):
        self.assertFalse(native_usable([row('아무개 이용자',i/20) for i in range(20)]))

    def test_critical_veto_even_engine_agreement(self):
        q=self.q();q['provenance']['answerEvidence']*=2
        self.assertEqual(validate(q)['grade'],'C');self.assertEqual(q['status'],'review')

    def test_answer_conflict(self):
        q=self.q();q['provenance']['answerEvidence'].append(dict(value=3))
        self.assertEqual(validate(q)['grade'],'D')

    def test_answer_exposure(self):
        q=self.q();q['solutions'][0][1][1]=.3
        self.assertEqual(validate(q)['grade'],'D')

    def test_native_is_not_automatic_proof(self):
        q=self.q();q['provenance']['native']=True
        self.assertNotEqual(validate(q)['grade'],'A')

    def test_actual_repeated_question_in_other_exam_preserved(self):
        one=self.q();two=copy.deepcopy(one);two['round']='2회'
        summary=validate_book([one,two]);self.assertEqual(summary['extracted'],2)
        self.assertNotIn('duplicate-identity',two['validation']['issues'])

    def test_duplicate_same_exam_held(self):
        one=self.q();two=copy.deepcopy(one)
        validate_book([one,two]);self.assertEqual(two['validation']['grade'],'D')

    def test_profile_rolls_back_regression(self):
        p=self.profile();candidate=copy.deepcopy(p);candidate['rules']['crop_padding']=.009
        def evaluate(obj,*_):return dict(critical=0,regressions=int(obj is candidate),holdout_correct=2 if obj is candidate else 1)
        result=improve(p,candidate,evaluate,['train'],['holdout'])
        self.assertEqual(result['rules'],p['rules']);self.assertFalse(result['history'][-1]['accepted'])

    def test_no_overlap_between_calibration_and_evaluation(self):
        p=self.profile()
        with self.assertRaises(ValueError):improve(p,p,None,['a'],['a'])

    def test_profile_guard(self):
        p=self.profile();p['rules']['validation']['scan_auto_approval']=True
        with self.assertRaises(ValueError):validate_profile(p)

    def test_store_survives_restart_and_unicode(self):
        with tempfile.TemporaryDirectory() as d:
            s=Store(d);s.put('원본',[1,'정답']);s.close();s=Store(d)
            self.assertEqual(s.get('원본'),[1,'정답']);self.assertIsNone(s.get('missing'));s.close()

    def test_concurrent_checkpoints_are_complete_json(self):
        from concurrent.futures import ThreadPoolExecutor
        from bank import save_json
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'status.json'
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(lambda n:save_json(path,dict(n=n,payload='x'*1000)),range(30)))
            self.assertEqual(len(json.loads(path.read_text())['payload']),1000)
            self.assertEqual(list(Path(d).glob('*.tmp')),[])

    def test_extract_written_parent_and_points(self):
        p=self.profile();rows=[row('12 비상콘센트에 대하여 답하시오. [3점]',.2),row('1) 전압을 쓰시오.',.25),row('2) 용량을 쓰시오.',.3),row('해답 1) 220V',.4)]
        qs,_=extract_page(1,dict(rows=rows,engine='windows-ko',native=False),dict(columns=1,gutter=.5),p)
        self.assertEqual(len(qs),1);self.assertEqual(qs[0]['points'],3)
        self.assertEqual([s['number'] for s in qs[0]['subquestions']],[1,2])
        self.assertTrue(all(s['parentId']==qs[0]['id'] for s in qs[0]['subquestions']))

    def test_subject_transition_does_not_change_previous_question(self):
        p=self.profile();p['kind']='choice'
        rows=[row('1 다음 중 옳은 것은?',.1,.1,.45),row('해설',.3,.12,.45),
              row('2 과목',.5,.55,.65),row('소방전기일반',.51,.68,.85),
              row('21 다음 중 옳은 것은?',.6,.55,.95),row('해설',.75,.6,.95)]
        qs,_=extract_page(1,dict(rows=rows,engine='windows-ko',native=False),dict(columns=2,gutter=.5),p,dict(subject='소방원론'))
        self.assertEqual([q['number'] for q in qs],[1,21])
        self.assertEqual([q['subject'] for q in qs],['소방원론','소방전기일반'])

    def test_metadata_evaluation_normalizes_only_spelling(self):
        from v2.evaluate import canonical
        self.assertEqual(canonical('03월 시행','round'),canonical('3월 시행','round'))
        self.assertEqual(canonical('제1회','round'),canonical('1회','round'))
        self.assertNotEqual(canonical('2회','round'),canonical('1회','round'))

    def test_ai_cannot_invent_evidence(self):
        ai=LocalAI();ai.request=lambda *args:dict(message=dict(content=json.dumps(dict(error_type='ocr',evidence_quotes=['invented'],suggestion='fix'))))
        result=ai.analyze([row('source',.2)],['error'])
        self.assertFalse(result['available']);self.assertIsNotNone(ai.disabled_reason)

    def test_ai_failure_does_not_abort(self):
        ai=LocalAI();ai.request=lambda *args:(_ for _ in ()).throw(RuntimeError('offline'))
        self.assertFalse(ai.analyze([],[])['available'])

    def test_remote_ai_is_prohibited(self):
        with self.assertRaises(ValueError):LocalAI('model:cloud')
        ai=LocalAI();ai.request=lambda *args:dict(remote_host='https://remote.example')
        self.assertFalse(ai.probe()['available'])

    def test_optional_representative_failure_does_not_abort_job(self):
        import importlib.util
        if importlib.util.find_spec('pymupdf') is None:self.skipTest('optional PyMuPDF fixture writer unavailable')
        import pymupdf
        from unittest.mock import patch
        from v2.pipeline import Job
        class FailingRepresentative:
            count=0
            def rows(self,*args,**kwargs):
                self.count+=1
                if self.count==1:raise RuntimeError('representative unavailable')
                return dict(rows=[],engine='test-stub',native=False)
            def close(self):pass
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);pdf=root/'blank-test-fixture.pdf'
            with pymupdf.open() as doc:
                doc.new_page();doc.new_page();doc.save(pdf)
            with patch('v2.pipeline.ROOT',root):
                job=Job(pdf,progress=lambda obj:None);job.engines.close();job.engines=FailingRepresentative()
                result=job.run(retry=False,export_banks=False)
                self.assertEqual(result['cursor'],3)
                self.assertEqual(result['questions'],[])
                state=json.loads((job.folder/'status.json').read_text(encoding='utf8'))
                self.assertEqual(state['page'],2)

    def test_tesseract_literal_quote_does_not_consume_tsv_rows(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from PIL import Image
        from v2.engines import Engines
        header='level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'
        data=header+'5\t1\t1\t1\t1\t1\t10\t10\t20\t10\t90\t"원문\n'+'5\t1\t1\t1\t2\t1\t10\t30\t20\t10\t90\t정답\n'
        with tempfile.TemporaryDirectory() as folder:
            store=Store(folder);engine=Engines(store,'test');image=Image.new('RGB',(100,100),'white')
            with patch('v2.engines.tesseract_binary',return_value='test-tesseract.exe'),patch('subprocess.run',return_value=SimpleNamespace(returncode=0,stdout=data.encode('utf8'),stderr=b'')):
                rows=engine.tesseract(image)
            self.assertEqual([r['text'] for r in rows],['"원문','정답'])
            image.close();engine.close();store.close()

    def test_source_pdf_cannot_be_an_output_target(self):
        from bank import export,save_json
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/'original.PDF';source.write_bytes(b'original-source-sentinel')
            with self.assertRaisesRegex(ValueError,'원본 PDF'):export(dict(pdf=str(source)),source)
            with self.assertRaisesRegex(ValueError,'원본 PDF'):save_json(source,dict(changed=True))
            self.assertEqual(source.read_bytes(),b'original-source-sentinel')

if __name__=='__main__':unittest.main()
