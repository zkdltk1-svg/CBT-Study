"""Bounded profile candidate trial against disjoint existing source references."""
import copy
import json
from bank import ROOT,pdfium,save_json
from .engines import Engines
from .extract import extract_page
from .evaluate import evaluate
from .profiles import improve,save_profile
from .store import Store
from .vision import landmarks
from .quality import validate

def main():
    legacy=json.loads((ROOT/'private/work/Fire-Electric-20220305.json').read_text(encoding='utf8'))
    folder=ROOT/'private/v2'/legacy['pdfId'][:16];profile=json.loads((folder/'profile.json').read_text(encoding='utf8'))
    store=Store(folder);engines=Engines(store,legacy['pdfId'],legacy['pdf']);cache={}
    candidate=copy.deepcopy(profile)
    training=[q['id'] for q in legacy['questions'] if q['page']==328]
    holdout=[q['id'] for q in legacy['questions'] if q['page']!=328]
    with pdfium.PdfDocument(legacy['pdf']) as doc:
        for n in sorted({q['page'] for q in legacy['questions']}):
            cache[n]=(engines.rows(doc,n),landmarks(doc,n,store,legacy['pdfId']))
    training_numbers={q['number'] for q in legacy['questions'] if q['page']==328}
    heights=[]
    import re
    for row in cache[328][0]['rows']:
        match=re.match(profile['rules']['question'],row['text'])
        if match and int(match[1]) in training_numbers:heights.append(row['box'][3]-row['box'][1])
    if not heights:raise ValueError('학습 표본의 원문 시작 좌표가 없습니다.')
    candidate['rules']['minimum_start_height']=round(min(heights)*.72,4)
    if candidate['rules']==profile['rules']:
        engines.close();store.close();print('No changed rule candidate; retained current profile');return
    baseline_good=set()
    def measure(p,train,held):
        extracted=[];context={}
        for n,(result,visual) in sorted(cache.items()):
            qs,context=extract_page(n,result,p['pages'][n-1],p,context,visual=visual)
            for q in qs:validate(q)
            extracted+=qs
        report=evaluate(legacy['questions'],extracted,[328])
        good={m['referenceId'] for m in report['details'] if m['geometry'] and m['answer'] and m['explanation']}
        if p is profile:baseline_good.update(good)
        return dict(critical=report['missing']+report['unmatchedCandidates'],
                    regressions=len(baseline_good-good),holdout_correct=len(good),
                    metrics={k:v for k,v in report.items() if k!='details'})
    outcome=improve(profile,candidate,measure,training,holdout)
    outcome['calibration'].update(training=training,holdout=holdout,status='legacy-reference-candidate-trial')
    save_json(folder/'profile-candidate-trial.json',outcome['history'][-1])
    # Record a rejected trial too, while preserving all prior rule values.
    save_profile(folder/'calibrated-profile.json',outcome)
    if outcome['history'][-1]['accepted']:save_profile(folder/'profile.json',outcome)
    engines.close();store.close()
    print(json.dumps(outcome['history'][-1],ensure_ascii=False))

if __name__=='__main__':main()
