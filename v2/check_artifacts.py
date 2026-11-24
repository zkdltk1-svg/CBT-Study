"""Validate all produced ZIPs against existing schema and original image hashes."""
import io
import json
import zipfile
from pathlib import Path
from PIL import Image
from bank import ROOT,sha,fingerprint,save_json

def main():
    rows=[]
    for path in (ROOT/'private/v2').rglob('*.zip'):
        with zipfile.ZipFile(path) as archive:
            data=archive.read('bank.json');bank=json.loads(data)
            assert archive.read('bank.sha256').decode()==sha(data)
            assert bank['format']==1
            ids=set()
            for q in bank['questions']:
                assert q['id'] not in ids;ids.add(q['id'])
                assert all(i in q['options'] for i in q['answer']['ids']),(path,q['id'])
                if q['status']=='ready':assert q['answer']['kind']!='unknown' and q['answer']['page'] and q['explanations']
            for name,expected in bank['hashes'].items():
                data=archive.read(name);assert sha(data)==expected
                with Image.open(io.BytesIO(data)) as image:image.verify()
            rows.append(dict(path=str(path),questions=len(bank['questions']),approved=sum(q['status']=='ready' for q in bank['questions']),images=len(bank['hashes']),bytes=path.stat().st_size))
    backup=sorted((ROOT/'private/backups').glob('pre-v2-*'))[0]
    manifest=json.loads((backup/'manifest.json').read_text(encoding='utf-8-sig'))
    sources=[]
    for entry in manifest:
        relative=Path(entry['path'])
        if relative.parts[0]=='input':
            path=ROOT/'private'/relative
            sources.append(dict(path=str(path),unchanged=fingerprint(path).lower()==entry['sha256'].lower()))
    assert all(s['unchanged'] for s in sources)
    save_json(ROOT/'private/v2/artifact-check.json',dict(banks=rows,originalPDFs=sources))
    print('PASS',len(rows),'ZIPs;',sum(r['images'] for r in rows),'PNGs;',len(sources),'unchanged original PDFs')

if __name__=='__main__':main()
