"""Small explicitly source-reviewed corpus. Never labels unreviewed pages as correct."""
import copy
import json
import uuid
from bank import ROOT,export,save_json,question,pdfium,page_image

def main():
    written=json.loads((ROOT/'private/work/written.json').read_text(encoding='utf8'))
    choice=json.loads((ROOT/'private/work/choice.json').read_text(encoding='utf8'))
    corpus=[]
    for proj in (choice,written):
        for q in proj['questions']:
            corpus.append(dict(pdfId=proj['pdfId'],page=q['page'],number=q['number'],areas=q['areas'],solutions=q['solutions'],
                answer=q['answer'],split='training',review='codex-visual-source-review',
                image=str(ROOT/'private/work'/('page328.png' if q['type']=='choice' else 'page556.png'))))
            if q['number']==21 and q['type']=='choice':
                corpus[-1]['continuationImage']=str(ROOT/'private/v2/source-page329.png')
    # Independent visual checks on source-rendered practical pages; unknown metadata
    # stays unknown. These three pages are not used to select template patches.
    for n,num,area,solution,points,subparts in [
        (542,1,[.085,.176,.925,.337],[.134,.347,.925,.84],8,0),
        (950,13,[.084,.069,.925,.386],[.134,.393,.925,.781],8,8),
        (1100,15,[.08,.329,.925,.462],[.13,.476,.925,.745],6,0)]:
        corpus.append(dict(pdfId=written['pdfId'],page=n,number=num,areas=[[n,area]],solutions=[[n,solution]],
            answer=dict(kind='self',ids=[],page=n),points=points,subquestionCount=subparts,
            year='2019' if n==542 else None,round='1회' if n==542 else None,
            split='holdout',review='codex-visual-source-review',
            image=str(ROOT/'private/v2'/written['pdfId'][:16]/f'sample-{n}.png')))
    legacy=json.loads((ROOT/'private/work/Fire-Electric-20220305.json').read_text(encoding='utf8'))
    for q in legacy['questions'][:4]:
        corpus.append(dict(pdfId=legacy['pdfId'],page=q['page'],number=q['number'],areas=q['areas'],solutions=q['solutions'],
            answer=q['answer'],split='training-page-excluded',review='codex-visual-source-review',
            note='source pages 322/323 inspected for answer-pair candidate; excluded from that candidate evaluation'))
    image_folder=ROOT/'private/v2/source-review';image_folder.mkdir(exist_ok=True)
    for proj in (choice,written):
        pages={p for record in corpus if record['pdfId']==proj['pdfId'] for p,_ in record['areas']+record['solutions']}
        with pdfium.PdfDocument(proj['pdf']) as doc:
            for page in pages:
                path=image_folder/f"{proj['pdfId'][:16]}-{page}.png"
                if not path.exists():
                    image=page_image(doc,page,1000);image.save(path);image.close()
        for record in corpus:
            if record['pdfId']==proj['pdfId']:
                record['images']=[dict(page=p,path=str(image_folder/f"{proj['pdfId'][:16]}-{p}.png")) for p in sorted({p for p,_ in record['areas']+record['solutions']})]
                record['image']=record['images'][0]['path']
    save_json(ROOT/'private/v2/source-ground-truth.json',dict(version=1,records=corpus,
        limitations=['12 directly reviewed questions; 9 on template/training-excluded pages and 3 practical validation questions',
                     'not 100-200 questions per book','legacy 76-question reference evaluation is separate',
                     'practical holdout year/round unverified except 542']))
    # Certified smoke-test banks use the existing source-checked areas verbatim.
    for name,proj in [('choice',choice),('written',written)]:
        sample=copy.deepcopy(proj);sample['id']=str(uuid.uuid5(uuid.NAMESPACE_URL,'v2-source-smoke-'+proj['pdfId']))
        sample['title']='V2 원본 대조 표본 · '+name;sample['version']=1
        for q in sample['questions']:
            q['id']=str(uuid.uuid5(uuid.UUID(sample['id']),str(q['number'])))
            q['provenance']=dict(engine='codex-visual-source-review',boundaryVerified=True,answerVerified=True,
                                 trainingSample=True,scope='this source region only')
        path=ROOT/'private/v2'/f'source-verified-{name}.zip'
        export(sample,path);save_json(path.with_suffix('.json'),sample)
    print('source reviewed corpus: 12 questions; certified compatibility banks: 4 choice + 1 written')

if __name__=='__main__':main()
