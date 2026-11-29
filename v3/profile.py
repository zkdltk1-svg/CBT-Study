"""Build an inactive, evidence-backed draft profile from a V3 survey."""
from v3.source_files import resolve_source
import argparse
import json
import statistics
from pathlib import Path
from PIL import Image


def build(survey, output):
    data=json.loads(survey.read_text(encoding='utf-8'))
    source=Path(data['source']).resolve()
    if not source.is_dir():
        raise ValueError('템플릿 초안은 현재 이미지 폴더 조사 결과만 지원합니다')
    if output.exists():
        raise ValueError('기존 프로파일을 덮어쓰지 않습니다')
    pages=data['pages']; questions=data['questions']
    if not pages: raise ValueError('조사 페이지가 없습니다')
    output.mkdir(parents=True)
    (output/'templates').mkdir()
    groups={1:[],2:[]}
    for page in pages:
        groups[page['columns']].append(page['page'])
    # Include each observed layout, then evenly spread representatives across the survey.
    chosen={values[len(values)//2] for values in groups.values() if values}
    target=min(20,len(pages))
    chosen.update(pages[round(i*(len(pages)-1)/max(1,target-1))]['page'] for i in range(target))
    by_index={p['page']:p for p in pages}; templates=[]
    for q in questions:
        if q['page'] not in chosen: continue
        page=by_index[q['page']]; start=q['provenance']['start']
        words=start.get('words',[])
        box=words[0]['box'] if words else start['box']
        # Without word coordinates the whole row is not a number template.
        if not words or not (0<=box[0]<box[2]<=1 and 0<=box[1]<box[3]<=1): continue
        path=(resolve_source(source, page['name'])).resolve()
        if source not in path.parents: raise ValueError('입력 경로 이탈')
        with Image.open(path) as image:
            w,h=image.size
            crop=image.crop((int(box[0]*w),int(box[1]*h),max(int(box[0]*w)+1,int(box[2]*w)),max(int(box[1]*h)+1,int(box[3]*h))))
            name=f"question-{q['page']:05}-{len(templates):03}.png"
            crop.save(output/'templates'/name); crop.close()
        templates.append(dict(kind='question-number-candidate',file='templates/'+name,
                              sourcePage=q['page'],sourceFile=page['name'],box=box,
                              recognizedNumber=q['number'],verified=False))
    profile=dict(format='cbt-v3-profile',version=1,status='draft-inactive',
        book='찐합격 소방설비기사 전기분야 필기',source=str(source),
        surveyPages=[p['page'] for p in pages],representativePages=sorted(chosen),
        columns={str(k):len(v) for k,v in groups.items()},
        medianGutter=statistics.median([p['gutter'] for p in pages if p['columns']==2]) if groups[2] else None,
        templates=templates, validation=dict(status='not-evaluated',independentPages=[],active=False),
        history=[dict(version=1,action='automatic-draft',sourceSurvey=str(survey))],
        limitations=['survey may cover only a subset', 'template labels and crops are unverified',
                     'answer, choice and explanation templates not implemented', 'no compatibility test'])
    (output/'profile.json').write_text(json.dumps(profile,ensure_ascii=False,indent=2),encoding='utf-8')
    return profile


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('survey',type=Path); p.add_argument('output',type=Path)
    a=p.parse_args(); result=build(a.survey,a.output)
    print(f"draft: {len(result['representativePages'])} pages, {len(result['templates'])} templates; inactive")


if __name__=='__main__': main()
