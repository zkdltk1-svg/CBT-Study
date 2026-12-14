"""문항 좌표는 페이지 폭과 높이에 대한 0~1 비율이다."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
import pypdfium2 as pdfium
from PIL import Image, ImageStat

ROOT = Path(__file__).resolve().parent
_SAVE_LOCK=threading.Lock()
def sha(data):
    return hashlib.sha256(data).hexdigest()

def fingerprint(path):
    with open(path, 'rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def page_image(doc, n, width=1700):
    if isinstance(doc, JpgDocument):
        return doc.image(n, width)
    if type(n) is not int or not 1 <= n <= len(doc):
        raise ValueError('원문 쪽 범위 오류')
    page = doc[n-1]
    try:
        bitmap = page.render(scale=width/page.get_width())
        try:
            return bitmap.to_pil().convert('RGB')
        finally:
            bitmap.close()
    finally:
        page.close()

def crop_image(img, rect):
    x, y, r, b = rect
    if not (0 <= x < r <= 1 and 0 <= y < b <= 1):
        raise ValueError('자르기 영역이 페이지를 벗어났습니다.')
    return img.crop(tuple(round(k*v) for k,v in zip(rect,(img.width,img.height)*2)))

def question(number, area, meta):
    return dict(id=str(uuid.uuid4()), rev=1, number=number, **meta, page=area[0],
                bookPage='', areas=[area], solutions=[], text='', options=[1,2,3,4],
                answer=dict(kind='unknown', ids=[], page=None), type='choice',
                status='extracted', reasons=[], tags=[])

def project(path):
    return dict(format=1,id=str(uuid.uuid4()),title=path.stem,version=1,pdf=str(path.resolve()),
                pdfId=fingerprint(path),questions=[],cursor=1,rules=[],settings={})

def jpg_project(root):
    from v3.source_files import safe_path
    root = Path(root).resolve()
    def natural(name):
        return [int(part) if part.isdigit() else part.casefold()
                for part in re.split(r'(\d+)', name)]
    paths = [p.relative_to(root) for p in root.rglob('*')
             if p.is_file() and p.suffix.lower() in ('.jpg', '.jpeg')]
    if len({p.name.casefold() for p in paths}) != len(paths):
        paths.sort(key=lambda p: (natural(p.parent.as_posix()), natural(p.name), p.as_posix()))
    else:
        paths.sort(key=lambda p: (natural(p.name), p.as_posix()))
    if not paths:
        raise ValueError('선택한 폴더에 JPG 또는 JPEG 파일이 없습니다.')
    pages = [dict(file=p.as_posix(), sha256=fingerprint(safe_path(root, p.as_posix()))) for p in paths]
    return dict(format=1, id=str(uuid.uuid4()), title=root.name, version=1, sourceType='jpg',
                jpgRoot=str(root), jpgPages=pages, pdfId=sha(json.dumps(pages, ensure_ascii=False).encode()),
                questions=[], cursor=1, rules=[], settings={})


class JpgDocument:
    def __init__(self, proj):
        from v3.source_files import safe_path
        validate_page_index(proj)
        self.pages = [(safe_path(proj['jpgRoot'], page['file']), page['sha256']) for page in proj['jpgPages']]

    def __len__(self):
        return len(self.pages)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        pass

    def image(self, n, width):
        if not 1 <= n <= len(self):
            raise ValueError('원본 이미지 쪽 범위 오류')
        path, expected = self.pages[n-1]
        data = path.read_bytes()
        if sha(data) != expected:
            raise ValueError(f'저장 이후 원본 이미지가 변경됐습니다: {path.name}')
        with Image.open(io.BytesIO(data)) as source:
            if source.format != 'JPEG':
                raise ValueError(f'JPEG 이미지가 아닙니다: {path.name}')
            image = source.convert('RGB')
        if width and image.width > width:
            image.thumbnail((width, round(image.height * width / image.width)), Image.Resampling.LANCZOS)
        return image


def validate_page_index(proj):
    """The ordered JPG list is part of the source identity, including relative paths."""
    pages = proj.get('jpgPages')
    if not isinstance(pages, list) or not pages:
        raise ValueError('JPG 원본 목록이 없습니다.')
    if proj.get('pdfId') != sha(json.dumps(pages, ensure_ascii=False).encode()):
        raise ValueError('저장된 JPG 원본 목록이 변경됐습니다.')
    names = set()
    for page in pages:
        key = page['file'].replace('\\', '/').casefold()
        if key in names or not re.fullmatch(r'[a-f0-9]{64}', page['sha256']):
            raise ValueError('JPG 원본 목록에 중복 또는 잘못된 식별값이 있습니다.')
        names.add(key)


def verified_pdf(proj):
    data = Path(proj['pdf']).read_bytes()
    if sha(data) != proj.get('pdfId'):
        raise ValueError('저장 이후 원본 PDF가 변경됐습니다. 동일한 원본 파일을 선택하세요.')
    return data


def verify_project(proj, progress=None):
    if proj.get('sourceType') != 'jpg':
        if fingerprint(proj['pdf']) != proj.get('pdfId'):
            raise ValueError('저장된 원본 PDF 식별값과 다릅니다.')
        return
    with JpgDocument(proj) as doc:
        for n,(path,expected) in enumerate(doc.pages, 1):
            data = path.read_bytes()
            if sha(data) != expected:
                raise ValueError(f'{n}쪽 원본 이미지가 변경됐습니다. {path.name}')
            with Image.open(io.BytesIO(data)) as image:
                if image.format != 'JPEG':
                    raise ValueError(f'{n}쪽은 JPEG 이미지가 아닙니다. {path.name}')
                image.verify()
            if progress:
                progress(n,len(doc))


def open_document(proj):
    if proj.get('sourceType') == 'jpg':
        return JpgDocument(proj)
    # PDFium consumes the exact byte string whose digest was verified.
    return pdfium.PdfDocument(verified_pdf(proj))


def publish_zip(temp, path):
    """Exclusive publication on both Windows and POSIX."""
    with zipfile.ZipFile(temp) as archive:
        if archive.testzip():
            raise ValueError('완성된 ZIP 검증에 실패했습니다.')
    if os.name == 'nt':
        os.rename(temp, path)
    else:
        os.link(temp, path)


def review_fingerprint(proj, item):
    fields = ('id', 'rev', 'certificate', 'year', 'round', 'subject', 'number',
              'page', 'areas', 'solutions', 'type', 'options', 'answer', 'text', 'bookPage')
    value = {key:item.get(key) for key in fields}
    value['source'] = proj['pdfId']
    return sha(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',',':')).encode())


def manual_review_matches(proj, item):
    note = item.get('manualReview')
    return (isinstance(note, dict) and note.get('sourceCompared') is True
            and note.get('automaticApproval') is False
            and isinstance(note.get('reviewer'), str) and bool(note['reviewer'].strip())
            and note.get('fingerprint') == review_fingerprint(proj, item))


def require_review(item, reasons):
    """An edit cannot carry the previous evidence over to the new revision."""
    item.update(status='review', reasons=list(reasons), rev=item['rev'] + 1, manualEdited=True)
    item.pop('manualReview', None)
    item.pop('validation', None)
    provenance = item.get('provenance')
    if isinstance(provenance, dict):
        provenance.update(boundaryVerified=False, answerVerified=False)
        provenance.pop('areas', None)


class CropWriter:
    """Share the verified crop path between legacy ZIP and reviewed collections."""
    def __init__(self, doc, jpg):
        self.doc = doc
        self.jpg = jpg
        self.page = self.image = None

    def close(self):
        if self.image is not None:
            self.image.close()
            self.image = self.page = None

    def render(self, src, q, write):
        for kind, field in [('areas', 'images'), ('solutions', 'explanations')]:
            q[field] = []
            for i, (page, box) in enumerate(src[kind]):
                if self.page != page:
                    self.close()
                    self.image = page_image(self.doc, page, None if self.jpg else 1700)
                    self.page = page
                with crop_image(self.image, box) as cut, io.BytesIO() as buffer:
                    if self.jpg or q['status'] == 'ready':
                        check_content(cut, q['number'], page)
                    cut.save(buffer, format='PNG')
                    name = f"images/{q['id']}-{field}-{i}.png"
                    write(name, buffer.getvalue())
                    q[field].append(name)
        q['sourcePages'] = [a[0] for a in src['areas']]
        q['explanationPages'] = [a[0] for a in src['solutions']]


def verify_crops(doc, q, *, jpg):
    """Inspect both image groups at export resolution before accepting a manual decision."""
    for page,box in q['areas'] + q['solutions']:
        if type(page) is not int or not 1 <= page <= len(doc):
            raise ValueError('원문 쪽 범위 오류')
        with page_image(doc,page,None if jpg else 1700) as image, crop_image(image,box) as cut:
            check_content(cut,q['number'],page)


def check_content(cut,number,page):
    gray = cut.convert('L')
    if (sum(gray.histogram()[:190]) < max(4,gray.width*gray.height*.0001)
            or ImageStat.Stat(gray).stddev[0] < 1):
        raise ValueError(f'{number}번 {page}쪽에 빈 이미지가 포함됐습니다. 원본 영역을 확인하세요.')


def save_json(path, obj):
    with _SAVE_LOCK:
        _save_json(path,obj)

def _save_json(path,obj):
    path=Path(path)
    if path.suffix.lower()=='.pdf':raise ValueError('원본 PDF 경로에는 작업 데이터를 저장할 수 없습니다.')
    if path.suffix.lower() in ('.jpg','.jpeg','.png','.webp','.tiff','.bmp','.tif','.zip'):
        raise ValueError('이미지 또는 문제은행 경로에는 작업 데이터를 저장할 수 없습니다.')
    # Distinct temporary files prevent concurrent checkpoint writers from truncating
    # or replacing each other's file. Replace only a fully flushed JSON document.
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',dir=path.parent,
                prefix=path.name+'.',suffix='.tmp',delete=False) as stream:
            temp=Path(stream.name)
            json.dump(obj,stream,ensure_ascii=False,indent=1)
            stream.flush();os.fsync(stream.fileno())
        for attempt in range(10):
            try:
                os.replace(temp,path)
                break
            except PermissionError:
                if attempt==9:raise
                time.sleep(.02*(attempt+1))
    finally:
        if temp is not None:temp.unlink(missing_ok=True)

def checks(q):
    issues=[]
    if (not all(str(q.get(k) or '').strip() for k in ('year','round','subject','certificate'))
            or not re.fullmatch(r'[0-9]+', str(q.get('number','')).strip())
            or int(q['number']) < 1):
        issues.append('연도·회차·과목·번호 확인')
    options=q.get('options', [])
    if q['type']=='choice' and (not 2<=len(options)<=10 or
            not all(type(v) is int and v>0 for v in options) or len(set(options))!=len(options)):
        issues.append('선택지 개수 이상')
    a=q['answer']
    kind=a.get('kind')
    ids=a.get('ids')
    if kind not in ('single','multiple','all','none','self') or type(a.get('page')) is not int or a['page']<1 or not q['solutions']:
        issues.append('정답 또는 원문 출처 미확인')
    elif a['page'] not in {p for p,_ in q['solutions']}:
        issues.append('정답 출처 페이지를 해설 영역에 추가하세요.')
    if (not isinstance(ids,list) or any(type(i) is not int or i not in options for i in ids)
            or len(set(ids))!=len(ids) or (kind=='single' and len(ids)!=1)
            or (kind=='multiple' and not ids) or (kind in ('all','none','self') and ids)):
        issues.append('정답 번호 확인')
    if q['type'] not in ('choice','written','calculation') or (q['type']=='choice')==(kind=='self'):
        issues.append('문항 유형과 정답 방식 불일치')
    if not q['areas']:
        issues.append('문제 이미지 없음')
    for field in ('areas','solutions'):
        previous=0
        for p,box in q[field]:
            if type(p) is not int or p<1 or p<previous:
                issues.append('쪽 번호·순서 확인')
            else:
                previous=p
            x,y,r,b=box
            if min(r-x,b-y)<.012 or not (0<=x<r<=1 and 0<=y<b<=1):
                issues.append('잘린 이미지 의심')
    for p,(x,y,r,b) in q['areas']:
        for sp,(sx,sy,sr,sb) in q['solutions']:
            if p==sp and min(r,sr)>max(x,sx) and min(b,sb)>max(y,sy):
                issues.append('해설 노출 의심')
    return sorted(set(issues))


def export(proj,path):
    path=Path(path)
    jpg = proj.get('sourceType') == 'jpg'
    if jpg and (path.suffix.lower() != '.zip' or Path(proj['jpgRoot']).resolve() in path.resolve().parents):
        raise ValueError('JPG 원본 폴더 밖에 ZIP으로 저장하세요.')
    if not jpg and (path.suffix.lower()=='.pdf' or path.resolve()==Path(proj['pdf']).resolve()):
        raise ValueError('원본 PDF 경로에는 문제은행을 저장할 수 없습니다.')
    if path.suffix.lower() != '.zip':
        raise ValueError('출력 파일은 ZIP으로 지정하세요.')
    if path.exists():
        raise FileExistsError('기존 문제은행은 보존됩니다. 새 ZIP 이름을 지정하세요.')
    questions=[q for q in proj['questions'] if q['status']=='ready'] if jpg else proj['questions']
    if not questions:
        raise ValueError('원문 대조를 완료해 사용 가능으로 표시한 문항이 없습니다.' if jpg else '문항이 없습니다.')
    groups={}
    if len({q['id'] for q in questions})!=len(questions):
        raise ValueError('중복 문항 식별자입니다.')
    for q in questions:
        if not re.fullmatch(r'[a-zA-Z0-9_-]+',q['id']):
            raise ValueError('잘못된 문항 식별자입니다.')
        if q['status']=='ready' and 'manualReview' in q and not manual_review_matches(proj, q):
            raise ValueError('검수한 원본이나 문항 정보가 달라졌습니다. 다시 검수하세요.')
        group=tuple(q[k] for k in ('certificate','year','round','subject'))
        groups.setdefault(group,{}).setdefault(int(q['number']),[]).append(q['id'])
    metadata={k:proj[k] for k in ('format','id','title','version','pdfId')}
    metadata.update(questions=[],hashes={})
    doc=open_document(proj)
    writer=CropWriter(doc, jpg)
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False,suffix='.tmp') as out:
            temp=Path(out.name)
        with zipfile.ZipFile(temp,'w',zipfile.ZIP_STORED) as z:
            def add_image(name, data):
                z.writestr(name, data)
                metadata['hashes'][name] = sha(data)

            for src in questions:
                q={k:v for k,v in src.items() if k not in ('areas','solutions')}
                q.setdefault('permanentId',q['id'])
                q['reasons']=sorted(set(q['reasons']+checks(src)))
                if q['status']=='ready' and q['reasons']:
                    raise ValueError(f"{q['number']}번 검수가 필요합니다. " + ' / '.join(q['reasons']))
                nums=groups[tuple(q[k] for k in ('certificate','year','round','subject'))]
                n=int(q['number'])
                if len(nums[n])>1:q['reasons'].append('중복 번호')
                if not jpg and n>min(nums) and n-1 not in nums:q['reasons'].append('앞 문항 번호 누락')
                if jpg and q['reasons']:
                    raise ValueError(f"{n}번: {' / '.join(q['reasons'])}")
                if q['reasons']:q['status']='review'
                writer.render(src, q, add_image)
                metadata['questions'].append(q)
            data=json.dumps(metadata,ensure_ascii=False,separators=(',',':')).encode()
            z.writestr('bank.json',data)
            z.writestr('bank.sha256',sha(data))
        if temp.stat().st_size>240*1024**2:raise ValueError('240 MB를 넘었습니다. 회차 단위로 나누어 내보내세요.')
        verify_project(proj)
        publish_zip(temp,path)
    finally:
        writer.close()
        doc.close()
        if 'temp' in locals():temp.unlink(missing_ok=True)
    return metadata

def ocr_lines(image):
    with tempfile.TemporaryDirectory() as tmp:
        file=Path(tmp)/'ocr.png'
        image.save(file)
        result=subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'ocr.ps1'),str(file)],
                              capture_output=True,timeout=90,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode:
            raise ValueError('Windows 한국어 OCR을 사용할 수 없습니다. 언어 옵션에서 한국어 OCR을 설치하세요.')
        rows=json.loads(result.stdout.decode('utf-8-sig'))
    return [(row['text'],min(w['y'] for w in row['words'])/image.height,
             min(w['x'] for w in row['words'])/image.width) for row in rows if row['words']]

def native_lines(page, left, right):
    """Use positioned native characters only when a column contains question text."""
    text=page.get_textpage()
    rows={}
    try:
        width,height=page.get_size()
        if page.get_rotation()!=0:return []
        for i in range(min(text.count_chars(),50000)):
            ch=text.get_text_range(i,1)
            if not ch or ch in ('\r','\n'):continue
            x,y,r,top=text.get_charbox(i)
            x=x/width
            if left<=x<right:
                line=round((height-y)/3)
                rows.setdefault(line,[]).append((x,(height-top)/height,ch))
        out=[]
        for chars in rows.values():
            chars.sort(key=lambda c:c[0])
            out.append((''.join(c[2] for c in chars).strip(),min(c[1] for c in chars),(chars[0][0]-left)/(right-left)))
        return sorted(out,key=lambda row:row[1])
    finally:
        text.close()

def solution_templates(doc, references, cols):
    # Derive tiny label patches from this user's approved solution crops.
    from PIL import ImageStat
    templates=[]
    for q in references:
        if q['status']!='ready' or not q['solutions']:continue
        p,(x,y,r,b)=q['solutions'][0]
        im=page_image(doc,p,700).convert('L')
        x0,y0=round(x*im.width),round(y*im.height)
        patch=im.crop((x0,y0,x0+26,y0+19))
        if ImageStat.Stat(patch).stddev[0]>26:
            templates.append((x,patch))
        if len(templates)>=6:break
    return templates

def locate_label(im, templates, left, right, top, bottom):
    from PIL import ImageChops, ImageStat
    if not templates:return None
    gray=im.resize((700,round(im.height*700/im.width))).convert('L')
    best=(18,None)
    for x,patch in templates:
        if not left<=x<right:continue
        xx=round(x*gray.width)
        for py in range(round(top*gray.height)+12,round(bottom*gray.height)-19,2):
            for px in range(max(0,xx-8),xx+9,2):
                candidate=gray.crop((px,py,px+patch.width,py+patch.height))
                diff=ImageStat.Stat(ImageChops.difference(candidate,patch)).mean[0]
                if diff<best[0]:best=(diff,py/gray.height)
    return best[1]

def detect(doc,n,cols,meta,references=()):
    img=page_image(doc,n,1500)
    found=[]
    templates=solution_templates(doc,references,cols)
    for c in range(cols):
        left,right=((0,1) if cols==1 else ((0,.52) if c==0 else (.52,1)))
        lines=[]
        if not isinstance(doc, JpgDocument):
            page=doc[n-1]
            try:
                lines=native_lines(page,left,right)
            finally:
                page.close()
        native=any(re.search(r'①|②|정답|해설|해답',row[0]) for row in lines)
        if not native:lines=ocr_lines(crop_image(img,[left,0,right,1]))
        starts=[]
        for i,(txt,y,x) in enumerate(lines):
            m=re.match(r'^\s*[★☆*\s]*(\d{1,3})\s*(?:[.)](?!\d)|번\s|\s+(?=[가-힣A-Za-z(])|$)',txt)
            if m and (not txt.strip().isdigit() or x<.23) and x<.4 and .055<y<.93 and int(m[1])>0:
                starts.append((i,int(m[1]),max(.01,y-.004)))
        starts.sort(key=lambda entry:entry[2])
        for j,(i,num,y) in enumerate(starts):
            end=starts[j+1][2] if j+1<len(starts) else .94
            if end-y<.015:continue
            body=[(t,k) for t,k,_ in lines if y<=k<end]
            split=next((max(y+.005,k-.004) for t,k in body if re.match(r'^[\s(【]*(해\s*[설답]|정\s*답)',t)),end)
            label=locate_label(img,templates,left,right,y,end) if split==end else None
            if label:split=label
            q=question(num,[n,[left,y,right,split]],meta)
            q['text']=' '.join(t for t,k in body if k<split)
            if split<end:q['solutions']=[[n,[left,split,right,end]]]
            q.update(status='review',reasons=['경계·정답 대조 필요'])
            keys=[]
            for text,k in body:
                match=re.fullmatch(r'\s*(?:정\s*답|답)\s*[:：]?\s*([①②③④⑤1-5])\s*',text)
                if match and k>=split:
                    value=match[1];keys.append('①②③④⑤'.index(value)+1 if value in '①②③④⑤' else int(value))
            if len(keys)==1:q['answer']=dict(kind='single',ids=keys,page=n)
            choices=re.findall(r'[①②③④⑤]',q['text'])
            if native and choices in [list('①②③④'),list('①②③④⑤')] and len(keys)==1 and split<end:
                q['options']=list(range(1,len(choices)+1))
                # A text match alone never constitutes a human source decision.
            found.append(q)
    return found
