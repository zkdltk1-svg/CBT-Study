"""Independent engines on registered source pages; scores are not accuracy."""
import json
import time
from bank import ROOT,pdfium,fingerprint,save_json
from .engines import Engines,environment
from .store import Store
from .extract import extract_page
from .vision import landmarks
from .quality import validate

def main():
    summary=[]
    for pdf in (ROOT/'private/input').glob('*.pdf'):
        key=fingerprint(pdf);folder=ROOT/'private/v2'/key[:16];store=Store(folder);engine=Engines(store,key,pdf)
        profile=json.loads((folder/'profile.json').read_text(encoding='utf8'))
        samples=[328,329,340] if '필기' in pdf.name else [542,556,950]
        with pdfium.PdfDocument(pdf) as doc:
            for n in samples:
                for name in ['windows-ko','tesseract']:
                    before=engine.cache_hits;start=time.monotonic();result=engine.rows(doc,n,width=2700,engine=name,force_ocr=True)
                    visual=landmarks(doc,n,store,key)
                    qs,context=extract_page(n,result,profile['pages'][n-1],profile,visual=visual)
                    for q in qs:validate(q)
                    save_json(folder/f'compare-{name}-{n}.json',dict(result=result,questions=qs))
                    row=dict(book=pdf.name,page=n,engine=name,seconds=time.monotonic()-start,
                             cacheHit=engine.cache_hits>before,renderWidth=2700,
                             questions=[q['number'] for q in qs],answers=[q['answer']['ids'] for q in qs],lines=len(result['rows']))
                    summary.append(row);print(row,flush=True)
        engine.close();store.close()
    save_json(ROOT/'private/v2/ocr-comparison.json',dict(environment=environment(),pages=summary,
                accuracy='unmeasured beyond explicitly source-reviewed fields; independent OCR agreement is not source accuracy'))

if __name__=='__main__':main()
