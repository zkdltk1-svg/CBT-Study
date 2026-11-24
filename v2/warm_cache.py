"""Read-only full-book survey/OCR benchmark. Checkpoint every page; reruns use cache."""
import argparse
import json
import time
from pathlib import Path
from bank import ROOT,fingerprint,pdfium,save_json
from .engines import Engines,environment
from .profiles import survey_page,create_profile,save_profile
from .store import Store


def warm(pdf,only_survey=False):
    key=fingerprint(pdf);folder=ROOT/'private/v2'/key[:16]
    store=Store(folder);engine=Engines(store,key,pdf);started=time.monotonic()
    doc=pdfium.PdfDocument(pdf)
    try:
        pages=[]
        for n in range(1,len(doc)+1):
            row=store.get('survey-v2:'+str(n))
            if row is None:
                row=survey_page(doc,n);store.put('survey-v2:'+str(n),row)
            pages.append(row)
            if n%100==0:print('survey',pdf.name,n,len(doc),flush=True)
        profile=create_profile(key,pdf.stem,pages)
        save_profile(folder/'profile.json',profile)
        save_json(folder/'environment.json',environment())
        print('survey complete',pdf.name,len(doc),round(time.monotonic()-started,2),flush=True)
        if only_survey:return
        for n in range(1,len(doc)+1):
            begin=time.monotonic()
            try:
                result=engine.rows(doc,n)
                store.put('page-result:'+str(n),dict(engine=result['engine'],lines=len(result['rows']),seconds=time.monotonic()-begin))
            except Exception as err:
                store.put('page-error:'+str(n),dict(error=str(err)))
            save_json(folder/'warm-status.json',dict(stage='ocr',page=n,total=len(doc),elapsed=time.monotonic()-started,cacheHits=engine.cache_hits))
            if n%20==0:print('ocr',pdf.name,n,len(doc),round(time.monotonic()-started,2),flush=True)
    finally:
        engine.close();doc.close();store.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--survey-only',action='store_true');args=parser.parse_args()
    for pdf in sorted((ROOT/'private/input').glob('*.pdf'),key=lambda f:('실기' in f.name,f.name)):
        warm(pdf,args.survey_only)
