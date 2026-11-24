"""Generate annotated source crops for independent visual ground truth collection."""
import json
from pathlib import Path
from PIL import Image,ImageDraw
from bank import ROOT,pdfium,fingerprint,page_image,save_json
from .engines import Engines
from .extract import extract_page
from .quality import validate
from .store import Store
from .vision import landmarks

def main():
    for pdf in (ROOT/'private/input').glob('*.pdf'):
        key=fingerprint(pdf);folder=ROOT/'private/v2'/key[:16];store=Store(folder);engines=Engines(store,key)
        profile=json.loads((folder/'profile.json').read_text(encoding='utf8'))
        pages=[322,328,350,400,550,650] if '필기' in pdf.name else [542,556,650,800,950,1100]
        results=[]
        with pdfium.PdfDocument(pdf) as doc:
            for n in pages:
                result=engines.rows(doc,n);visual=landmarks(doc,n,store,key);qs,context=extract_page(n,result,profile['pages'][n-1],profile,visual=visual)
                for q in qs:validate(q)
                results.append(dict(page=n,questions=qs,context=context))
                im=page_image(doc,n,1000);draw=ImageDraw.Draw(im)
                for i,q in enumerate(qs):
                    for _,box in q['areas']:
                        draw.rectangle(tuple(v*(im.width if j%2==0 else im.height) for j,v in enumerate(box)),outline='red',width=2)
                        draw.text((box[0]*im.width,box[1]*im.height),str(q['number']),fill='red')
                im.save(folder/f'sample-{n}.png');im.close()
                save_json(folder/f'rows-{n}.json',result)
        save_json(folder/'sample-extraction.json',results);engines.close();store.close()

if __name__=='__main__':main()
