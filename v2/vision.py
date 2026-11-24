"""Source-derived visual landmarks. Templates are private, book-scoped, versioned."""
import base64
import io
import json
from pathlib import Path
from PIL import Image
from bank import page_image,save_json,ROOT,fingerprint,pdfium


def bootstrap_registered_references():
    """Only these source landmarks were visually checked; never treated as test data."""
    sources=[('필기',328,[('solution',[105,320,140,350],None),('answer-label',[459,732,481,751],None),
        ('choice',[142,865,165,889],1),('choice',[310,865,333,889],2),
        ('choice',[142,896,165,920],3),('choice',[310,896,333,920],4)]),
        ('실기',556,[('solution',[133,1030,200,1062],None),('explanation',[133,1130,200,1164],None)])]
    for key,n,boxes in sources:
        pdf=next((ROOT/'private/input').glob('*'+key+'*'))
        pdf_hash=fingerprint(pdf);folder=ROOT/'private/v2'/pdf_hash[:16]
        with pdfium.PdfDocument(pdf) as doc:
            image=page_image(doc,n,1000)
            templates=[]
            for kind,box,value in boxes:
                crop=image.crop(box);buffer=io.BytesIO();crop.save(buffer,format='PNG');crop.close()
                templates.append(dict(kind=kind,value=value,sourcePage=n,sourceBox=[v/(image.width if i%2==0 else image.height) for i,v in enumerate(box)],png=base64.b64encode(buffer.getvalue()).decode()))
            image.close()
        save_json(folder/'landmarks.json',dict(pdfId=pdf_hash,renderWidth=1000,version=1,trainingPages=[n],templates=templates))


def landmarks(doc,n,store,pdf_hash):
    folder=store.folder;path=folder/'landmarks.json'
    if not path.exists():return []
    spec=json.loads(path.read_text(encoding='utf8'))
    if spec['pdfId']!=pdf_hash:return []
    from .store import digest
    key='vision:'+digest([pdf_hash,n,spec,'vision-v3'])
    cached=store.get(key)
    if cached is not None:return cached
    try:
        import cv2
        import numpy as np
    except ImportError:return []
    image=page_image(doc,n,spec['renderWidth']);gray=np.array(image.convert('L'));height,width=gray.shape
    hits=[]
    try:
        for template in spec['templates']:
            with Image.open(io.BytesIO(base64.b64decode(template['png']))) as patch:
                original=np.array(patch.convert('L'))
            scales=[.75,.85,1,1.12] if template['kind']=='choice' else [.92,1,1.08]
            for scale in scales:
                patch=cv2.resize(original,None,fx=scale,fy=scale)
                ph,pw=patch.shape
                matches=cv2.matchTemplate(gray,patch,cv2.TM_CCOEFF_NORMED)
                threshold=.80 if template['kind']=='choice' else .78 if template['kind']=='answer-pair' else .76
                for _ in range(150):
                    _,score,_,(x,y)=cv2.minMaxLoc(matches)
                    if score<threshold:break
                    hits.append(dict(kind=template['kind'],value=template['value'],score=round(score,4),
                                     box=[x/width,y/height,(x+pw)/width,(y+ph)/height],engine='opencv-template',
                                     sourcePage=template['sourcePage'],templateVersion=spec['version']))
                    matches[max(0,y-ph//2):y+ph//2+1,max(0,x-pw//2):x+pw//2+1]=0
        selected=[]
        for hit in sorted(hits,key=lambda h:h['score'],reverse=True):
            x,y,r,b=hit['box']
            if any(h['kind']==hit['kind'] and abs(h['box'][0]-x)<.015 and abs(h['box'][1]-y)<.012 for h in selected):continue
            if hit['kind']=='answer-pair':
                second=max((h['score'] for h in hits if h['kind']=='answer-pair' and h['value']!=hit['value'] and abs(h['box'][0]-x)<.015 and abs(h['box'][1]-y)<.012),default=0)
                hit['classMargin']=round(hit['score']-second,4)
            selected.append(hit)
        store.put(key,selected);return selected
    finally:image.close()

if __name__=='__main__':bootstrap_registered_references()
