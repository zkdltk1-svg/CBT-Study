"""Survey pages and produce review-only candidates; never changes source files."""
import argparse
import hashlib
import io
import json
import re
import time
import zipfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps
import pypdfium2 as pdfium

from v2.engines import WindowsOCR
from v2.extract import extract_page
from v2.profiles import create_profile
from v2.quality import validate_book


def natural(s):
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r'(\d+)', str(s))]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def layout(image):
    # Work on a bounded analysis copy, never on the source crop.
    im = ImageOps.grayscale(image)
    im.thumbnail((1200, 1600))
    a = np.asarray(im)
    ink = (a < 180).astype(np.uint8)
    h, w = ink.shape
    projection = ink[int(.08*h):int(.92*h)].mean(axis=0)
    smooth = np.convolve(projection, np.ones(max(3, w//100))/max(3, w//100), mode='same')
    lo, hi = int(w*.38), int(w*.62)
    x = lo + int(np.argmin(smooth[lo:hi]))
    side = float(np.mean(np.r_[smooth[int(w*.1):int(w*.35)], smooth[int(w*.65):int(w*.9)]]))
    gutter = float(smooth[x]); two = side > .01 and gutter < side*.22
    # A full-width exam heading can fill an otherwise empty gutter. Inspect the
    # lower body separately, but require substantial ink on both sides and a
    # pronounced gutter. The result is still only a layout candidate.
    if not two:
        body = ink[int(.30*h):int(.92*h)]
        body_projection = body.mean(axis=0)
        body_smooth = np.convolve(body_projection, np.ones(max(3, w//100))/max(3, w//100), mode='same')
        body_x = lo + int(np.argmin(body_smooth[lo:hi]))
        left = float(body[:, int(.10*w):int(.35*w)].mean())
        right = float(body[:, int(.65*w):int(.90*w)].mean())
        body_side = (left + right) / 2
        if min(left, right) > .025 and body_smooth[body_x] < body_side*.12:
            two = True
            x, gutter, side = body_x, float(body_smooth[body_x]), body_side
    components, _, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    useful = sum(1 for s in stats[1:] if 3 <= s[4] <= .02*w*h)
    return dict(columns=2 if two else 1, gutter=round(x/w, 4),
                gutterInk=round(gutter, 5), sideInk=round(side, 5),
                connectedComponents=useful, ink=round(float(ink.mean()), 5))


def sources(path):
    if path.is_dir():
        from v3.source_files import image_files, refresh_sources
        path=path.resolve();refresh_sources();files=image_files(path)
        for p in files:
            data = p.read_bytes()
            yield p.relative_to(path).as_posix(), data, Image.open(io.BytesIO(data)).convert('RGB')
    elif path.suffix.lower() == '.zip':
        with zipfile.ZipFile(path) as z:
            names = sorted((n for n in z.namelist() if not n.endswith('/') and Path(n).suffix.lower() in ('.jpg','.jpeg','.png')), key=natural)
            for name in names:
                data = z.read(name)
                yield name, data, Image.open(io.BytesIO(data)).convert('RGB')
    elif path.suffix.lower() == '.pdf':
        with pdfium.PdfDocument(path) as doc:
            for i in range(len(doc)):
                page = doc[i]
                try:
                    im = page.render(scale=1.5).to_pil().convert('RGB')
                finally:
                    page.close()
                yield f'page-{i+1:05}.png', im.tobytes(), im
    else:
        raise ValueError('지원 입력: 이미지 폴더, 이미지 ZIP, PDF')


def run(source, out, start, count, ocr):
    source = source.resolve(); out = out.resolve()
    if source == out or (source.is_dir() and source in out.parents):
        raise ValueError('출력 폴더는 원본 이미지 폴더 외부여야 합니다')
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError('기존 결과를 보존하려면 빈 출력 폴더를 사용하세요')
    started = time.perf_counter(); pages=[]; questions=[]; seen={}; context={}; worker=WindowsOCR() if ocr else None
    try:
        for index, (name, data, image) in enumerate(sources(source), 1):
            if index < start:
                image.close(); continue
            if index >= start+count:
                image.close(); break
            digest=sha(data); info=layout(image)
            info.update(page=index, name=name, width=image.width, height=image.height, sha256=digest,
                        duplicateOf=seen.get(digest), pdfType='unverified', tiles=[0]*16,
                        signature='survey')
            seen.setdefault(digest,index)
            if worker:
                analysis=image.copy(); analysis.thumbnail((1800, 2400))
                rows=worker.recognize(analysis); analysis.close()
                profile=create_profile('v3-survey',source.stem,[info]); profile['kind']='choice'
                found,context=extract_page(index,dict(rows=rows,engine='windows-ko',native=False),info,profile,context)
                for q in found:
                    q['provenance']['sourceFile']=name
                questions.extend(found)
            else:
                found=[]
            display=image.copy(); display.thumbnail((1200,1600)); draw=ImageDraw.Draw(display)
            w,h=display.size
            if info['columns']==2:
                x=int(info['gutter']*w); draw.line((x,0,x,h),fill='blue',width=3)
            for q in found:
                for _,(x,y,r,b) in q['areas']:
                    draw.rectangle((int(x*w),int(y*h),int(r*w),int(b*h)),outline='red',width=3)
                    draw.text((int(x*w)+3,int(y*h)+3),str(q['number']),fill='red')
                for _,(x,y,r,b) in q['solutions']:
                    draw.rectangle((int(x*w),int(y*h),int(r*w),int(b*h)),outline='green',width=3)
            display.save(out/f'debug-{index:05}.png'); display.close(); image.close()
            pages.append(info)
            print(f'{index}: {name} / {len(found)} candidates',flush=True)
    finally:
        if worker: worker.close()
    if not pages: raise ValueError('선택 범위에 이미지가 없습니다')
    summary=validate_book(questions)
    # V3 has no validated automatic ownership or boundary certification yet.
    for q in questions:
        q['status']='review'
    summary.update(approved=0,held=len(questions),coverageVerified=False)
    report=dict(source=str(source), pages=pages, questions=questions, validation=summary,
                elapsedSeconds=round(time.perf_counter()-started,3), ocr=ocr,
                limitations=['review only', 'no source-verified boundaries or answer ownership',
                             'duplicate detection only within selected pages', 'PDF rendered without text-layer analysis'])
    (out/'survey.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path); p.add_argument('output',type=Path)
    p.add_argument('--start',type=int,default=1); p.add_argument('--count',type=int,default=20)
    p.add_argument('--ocr',action='store_true',help='V2 Windows OCR 후보 추출 (전 페이지 OCR; 임시 경로)')
    a=p.parse_args()
    if a.start<1 or a.count<1: p.error('start/count must be positive')
    run(a.source,a.output,a.start,a.count,a.ocr)


if __name__=='__main__': main()
