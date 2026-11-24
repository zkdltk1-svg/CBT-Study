"""Optional PyMuPDF source evidence: fonts, colours, words, vectors and images."""
import json
from pathlib import Path
from bank import ROOT,fingerprint,save_json
from .store import Store
from .engines import native_usable


def page_evidence(page):
    width,height=page.rect.width,page.rect.height
    norm=lambda b:[v/(width if i%2==0 else height) for i,v in enumerate(b)]
    rows=[];fonts={}
    for block in page.get_text('dict')['blocks']:
        for line in block.get('lines',[]):
            spans=line.get('spans',[])
            if not spans:continue
            words=[]
            for span in spans:
                box=norm(span['bbox']);font=dict(name=span['font'],size=span['size'],color=span['color'],flags=span['flags'])
                fonts[(span['font'],round(span['size'],1),span['color'])]=font
                words.append(dict(text=span['text'],box=box,font=font))
            rows.append(dict(text=''.join(s['text'] for s in spans),box=norm(line['bbox']),words=words,engine='pymupdf'))
    return dict(rows=rows,fonts=list(fonts.values()),
                vectors=[norm(d['rect']) for d in page.get_drawings()[:10000]],
                images=[norm(i['bbox']) for i in page.get_image_info()[:10000]],
                nativeUsable=native_usable(rows))


def main():
    import pymupdf
    for path in (ROOT/'private/input').glob('*.pdf'):
        key=fingerprint(path);folder=ROOT/'private/v2'/key[:16];store=Store(folder)
        with pymupdf.open(path) as doc:
            for index,page in enumerate(doc,1):
                if store.get('native-evidence:'+str(index)) is None:
                    store.put('native-evidence:'+str(index),page_evidence(page))
        profile=json.loads((folder/'profile.json').read_text(encoding='utf8'))
        profile['nativeEvidence']=dict(engine='pymupdf',cache='cache.sqlite:native-evidence:<page>',
                                      fields=['fonts','colors','positioned spans','vectors','images'])
        save_json(folder/'profile.json',profile);store.close()
        print(path.name,'native evidence',len(doc) if not doc.is_closed else 'complete',flush=True)

if __name__=='__main__':main()
