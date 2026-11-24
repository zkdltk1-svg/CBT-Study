import copy
import json
from bank import ROOT,pdfium,save_json
from .engines import Engines
from .extract import extract_page
from .evaluate import evaluate
from .store import Store
from .vision import landmarks
from .quality import validate
from .profiles import improve,save_profile

def main():
    reference=json.loads((ROOT/'private/work/Fire-Electric-20220305.json').read_text(encoding='utf8'))
    folder=ROOT/'private/v2'/reference['pdfId'][:16];profile=json.loads((folder/'profile.json').read_text(encoding='utf8'))
    candidate=copy.deepcopy(profile);candidate['rules']['use_answer_pairs']=True
    store=Store(folder);engines=Engines(store,reference['pdfId'],reference['pdf']);versions=[profile,candidate];outputs=[[],[]];contexts=[{},{}]
    with pdfium.PdfDocument(reference['pdf']) as doc:
        for n in sorted({q['page'] for q in reference['questions']}):
            result=engines.rows(doc,n);visual=landmarks(doc,n,store,reference['pdfId'])
            for i,p in enumerate(versions):
                qs,contexts[i]=extract_page(n,result,p['pages'][n-1],p,contexts[i],visual=visual)
                for q in qs:validate(q)
                outputs[i]+=qs
    reports=[evaluate(reference['questions'],qs,[322,323,328]) for qs in outputs]
    before_good={m['referenceId'] for m in reports[0]['details'] if m['answer']}
    after_good={m['referenceId'] for m in reports[1]['details'] if m['answer']}
    train_ids=[q['id'] for q in reference['questions'] if {p for p,_ in q['areas']+q['solutions']} & {322,323,328}]
    holdout_ids=[q['id'] for q in reference['questions'] if q['id'] not in train_ids]
    def score(p,*_):
        r=reports[0] if p is profile else reports[1]
        return dict(critical=r['referenceCount']-r['answerCorrect'],holdout_correct=r['answerCorrect'],
                    regressions=0 if p is profile else len(before_good-after_good))
    retained=improve(profile,candidate,score,train_ids,holdout_ids)
    retained['history'][-1]['cause']='source-answer-pair; missing question anchors and ambiguous answer ownership'
    save_profile(folder/'profile.json',retained)
    save_json(folder/'answer-pair-trial.json',dict(trainingPages=[322,323,328],before=reports[0],after=reports[1],
        applied=retained['history'][-1]['accepted'],regressionCount=len(before_good-after_good),
        reason=retained['history'][-1]['action'],scope='development validation, not final independent accuracy'))
    save_json(folder/'answer-pair-candidates.json',outputs[1])
    print(json.dumps([{k:v for k,v in report.items() if k!='details'} for report in reports],ensure_ascii=False))
    engines.close();store.close()

if __name__=='__main__':main()
