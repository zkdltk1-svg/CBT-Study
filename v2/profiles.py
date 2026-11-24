import copy
import json
import math
import re
import statistics
from pathlib import Path
from PIL import ImageOps, ImageStat
from bank import page_image, save_json
from .engines import native, native_usable
from .store import digest

RULES = dict(question=r'^\s*[★☆*\s]*(\d{1,3})\s*(?:[.)](?!\d)|번\s|\s+(?=[가-힣A-Za-z(])|$)',
             solution=r'^\s*[（(【\[]*\s*(?:해\s*[설답]|정\s*답)',
             answer=r'(?:정\s*답|답)\s*[:：]?\s*([①②③④⑤1-5])\s*$',
             choices='①②③④⑤', metadata='explicit page/header evidence only',
             continuation='hold unless next-column/page leading region has explicit ownership',
             columns='projection gutter + OCR question alignment',
             crop_padding=.004, minimum_y=.055, maximum_y=.94,
             minimum_start_height=0.0,use_visual_landmarks=True,
             question_x_max_choice=.30,question_x_max_written=.18,
             ocr=dict(primary='windows-ko',width=1800,retry_width=2600,max_pixels=12000000),
             validation=dict(max_attempts=5,stop_no_improvement=2,critical_veto=True,
                             thresholds_provisional=True,scan_auto_approval=False))


def survey_page(doc,n):
    image=page_image(doc,n,420)
    gray=ImageOps.grayscale(image)
    try:
        w,h=gray.size
        pixels=gray.load()
        columns=[sum(pixels[x,y]<170 for y in range(int(h*.07),int(h*.93)))/(h*.86) for x in range(w)]
        central=range(int(w*.4),int(w*.61))
        gutter=min(central,key=lambda x:sum(columns[max(0,x-2):x+3]))/w
        center_ink=sum(columns[int(w*(gutter-.012)):int(w*(gutter+.012))])/max(1,int(w*.024))
        avg=statistics.mean(columns[int(w*.1):int(w*.9)])
        cols=2 if center_ink<avg*.20 and .43<gutter<.58 else 1
        occupied=[x for x,v in enumerate(columns) if v>.015]
        margins=[occupied[0]/w,occupied[-1]/w] if occupied else [0,1]
        ink=statistics.mean(columns)
        # Coarse 4x4 coverage preserves layout changes, not question content.
        tiles=[]
        for yy in range(4):
            for xx in range(4):
                tile=gray.crop((xx*w//4,yy*h//4,(xx+1)*w//4,(yy+1)*h//4))
                tiles.append(round(ImageStat.Stat(tile).mean[0]/16))
                tile.close()
    finally: gray.close();image.close()
    page=doc[n-1]
    try:
        rows=native(page)
        objects={}
        try:
            for obj in page.get_objects():
                key=str(obj.type);objects[key]=objects.get(key,0)+1
        except Exception: pass
        usable=native_usable(rows)
        text=' '.join(r['text'] for r in rows)
        size=list(page.get_size())
    finally: page.close()
    return dict(page=n,size=size,columns=cols,gutter=round(gutter,3),margins=margins,
                ink=round(ink,4),tiles=tiles,objects=objects,nativeUsable=usable,
                pdfType='text' if usable else 'scan-with-overlay' if rows else 'scan',
                pageClass='blank-candidate' if ink<.002 else 'unclassified',
                signature=digest([cols,[round(k/2)*2 for k in tiles]])[:16],
                nativePreview=text[:500])


def representative_pages(pages):
    count=len(pages)
    target=min(count,max(20,min(60,25+len({p['signature'] for p in pages})//30)))
    chosen={1,count}
    for i in range(target):chosen.add(1+round(i*(count-1)/max(1,target-1)))
    # Stratify over the entire book, then include strongest layout transitions.
    transitions=[]
    for left,right in zip(pages,pages[1:]):
        distance=sum(abs(a-b) for a,b in zip(left['tiles'],right['tiles']))
        if left['columns']!=right['columns']:distance+=10
        transitions.append((distance,right['page']))
    for _,n in sorted(transitions,reverse=True)[:max(4,target//4)]:chosen.add(n)
    return sorted(chosen)


def create_profile(pdf_hash,title,pages):
    reps=representative_pages(pages)
    segments=[]
    for p in pages:
        key=(p['columns'],p['pdfType'])
        if not segments or key!=tuple(segments[-1]['layout']):
            segments.append(dict(first=p['page'],last=p['page'],layout=list(key)))
        else: segments[-1]['last']=p['page']
    return dict(format='cbt-book-profile',version=1,pdfId=pdf_hash,title=title,
        certificate='소방설비기사(전기)' if '소방' in title and '전기' in title else '',
        kind='written' if '실기' in title else 'choice',publisher=None,edition=None,
        identificationEvidence='filename; publisher/edition unverified',pages=pages,
        segments=segments,representatives=reps,rules=copy.deepcopy(RULES),
        styleFingerprint=digest([p['columns'] for p in pages[::max(1,len(pages)//30)]]),
        history=[],calibration=dict(status='unverified',training=[],holdout=[]))


def validate_profile(profile):
    if profile.get('format')!='cbt-book-profile' or not isinstance(profile.get('version'),int):raise ValueError('프로파일 형식 오류')
    rules=profile['rules']
    for name in ('question','solution','answer'):re.compile(rules[name])
    if not .0<=rules['crop_padding']<=.02:raise ValueError('영역 여백 범위 오류')
    if not 0<=rules.get('minimum_start_height',0)<=.04:raise ValueError('문항 시작 글자 높이 범위 오류')
    if not 1<=rules['validation']['max_attempts']<=5:raise ValueError('재처리 횟수 범위 오류')
    if rules['validation'].get('scan_auto_approval') is not False:raise ValueError('검증되지 않은 스캔 자동 승인 규칙은 가져올 수 없습니다.')
    return profile


def improve(profile,candidate,evaluate,training,holdout):
    """Promote only on independent holdout gain and zero regression on good cases."""
    validate_profile(candidate)
    if not training or not holdout or set(training)&set(holdout):raise ValueError('독립 검증 표본이 필요합니다.')
    before=evaluate(profile,training,holdout);after=evaluate(candidate,training,holdout)
    accepted=(after['critical']<=before['critical'] and after['regressions']==0 and
              (after['holdout_correct']>before['holdout_correct'] or
               (after['critical']<before['critical'] and after['holdout_correct']>=before['holdout_correct'])))
    result=copy.deepcopy(candidate if accepted else profile)
    result['history'].append(dict(candidate=digest(candidate['rules']),accepted=accepted,before=before,after=after,
                                  cause='rule-candidate',action='promote' if accepted else 'rollback'))
    if accepted:result['version']=profile['version']+1
    return result


def save_profile(path,profile):
    validate_profile(profile);save_json(Path(path),profile)
