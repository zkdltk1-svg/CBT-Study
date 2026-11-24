"""Source image landmarks from four directly inspected printed answer pairs."""
import base64
import io
import json
from bank import ROOT,pdfium,page_image,fingerprint,save_json

def main():
    pdf=next((ROOT/'private/input').glob('*필기*'));key=fingerprint(pdf);folder=ROOT/'private/v2'/key[:16]
    spec=json.loads((folder/'landmarks.json').read_text(encoding='utf8'))
    spec['templates']=[t for t in spec['templates'] if t['kind']!='answer-pair']
    with pdfium.PdfDocument(pdf) as doc:
        for page,box,value in [(322,[916,985,959,1010],1),(323,[421,877,466,903],4),
                               (328,[458,730,505,755],3),(328,[458,1273,505,1299],2)]:
            image=page_image(doc,page,1000);patch=image.crop(box);data=io.BytesIO();patch.save(data,format='PNG')
            spec['templates'].append(dict(kind='answer-pair',value=value,sourcePage=page,
                sourceBox=[v/(image.width if i%2==0 else image.height) for i,v in enumerate(box)],
                png=base64.b64encode(data.getvalue()).decode(),review='codex-direct-source-inspection'))
            patch.close();image.close()
    spec.update(version=2,trainingPages=[322,323,328])
    save_json(folder/'landmarks.json',spec)
    print('source answer-pair templates saved; training pages 322,323,328 excluded from holdout')

if __name__=='__main__':main()
