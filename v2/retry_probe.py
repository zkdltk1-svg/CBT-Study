import copy
import json
from bank import ROOT,pdfium,save_json
from .pipeline import Job

def main():
    pdf=next((ROOT/'private/input').glob('*필기*'));job=Job(pdf,progress=lambda obj:None)
    profile=json.loads((job.folder/'profile.json').read_text(encoding='utf8'))
    targets=[copy.deepcopy(q) for q in job.proj['questions'] if q['page']==328][:2]
    with pdfium.PdfDocument(pdf) as doc:
        for q in targets:
            job.retry_question(doc,q,profile,profile['pages'][q['page']-1])
            count=len(q.get('retry',[]))
            job.retry_question(doc,q,profile,profile['pages'][q['page']-1])
            assert count==len(q.get('retry',[])),'stopped candidates must not loop'
    save_json(job.folder/'retry-probe.json',dict(targets=targets,attempted=len(targets),
        ready=sum(q['status']=='ready' for q in targets),scope='two selected known failure cases, not whole-book retry success'))
    job.engines.close();job.store.close();print('retry probe',len(targets),'targets; pass',sum(q['status']=='ready' for q in targets))

if __name__=='__main__':main()
