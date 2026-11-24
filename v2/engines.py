"""Read-only PDF analysis and bounded, serial OCR. No model downloads."""
import importlib.util
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import tempfile
import threading
import time
from PIL import Image, ImageOps, ImageFilter
from bank import ROOT, native_lines, page_image
from .store import digest


def tesseract_binary():
    private=ROOT/'private/tools/tesseract/tesseract.exe'
    return str(private) if private.is_file() else shutil.which('tesseract')


def environment():
    import importlib.metadata as meta
    packages = {}
    for name in ['pypdfium2', 'Pillow', 'PyMuPDF', 'opencv-python-headless', 'paddleocr', 'paddlepaddle', 'psutil']:
        try: packages[name] = meta.version(name)
        except meta.PackageNotFoundError: packages[name] = None
    return dict(packages=packages, tesseract=tesseract_binary(), ollama=shutil.which('ollama'),
                policy='local-only; sequential CPU; optional engines never auto-download models')


def native(page):
    # PDFium remains the renderer used by the existing application.
    rows = []
    for text, y, x in native_lines(page, 0, 1):
        rows.append(dict(text=text, box=[x, y, min(1, x+.5), min(1, y+.015)], engine='pdfium'))
    return rows


def native_usable(rows):
    text = ' '.join(r['text'] for r in rows if .055 < r['box'][1] < .94)
    # Repeated watermarks and vertical edge text are not useful question text.
    body = [r for r in rows if .055 < r['box'][1] < .94 and .04 < r['box'][0] < .90 and len(r['text']) > 12]
    return len(body) >= 8 and len(text) > 400 and text.count('\ufffd') / max(1, len(text)) < .01 and any(t in text for t in ['①','②','해설','해답','정답'])


def preprocess(image, variant=0):
    if variant == 0: return image.copy(), 0
    gray = ImageOps.autocontrast(image.convert('L'))
    angle = 0
    if importlib.util.find_spec('cv2'):
        import cv2
        import numpy as np
        array = np.array(gray)
        lines = cv2.HoughLinesP(cv2.Canny(array, 60, 180), 1, np.pi/1800, 100,
                                minLineLength=image.width//4, maxLineGap=20)
        if lines is not None:
            angles = [float(np.degrees(np.arctan2(y2-y1,x2-x1))) for [[x1,y1,x2,y2]] in lines if abs(y2-y1)<abs(x2-x1)*.06]
            if angles: angle = float(np.median(angles))
        if .15 < abs(angle) < 3:
            gray = gray.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=255)
    if variant >= 2: gray = gray.filter(ImageFilter.MedianFilter(3))
    return gray, angle


class WindowsOCR:
    def __init__(self):
        self.proc = None
        self.responses = queue.Queue()

    def start(self):
        self.proc = subprocess.Popen(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(ROOT/'ocr_worker.ps1')],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding='utf-8', creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        proc = self.proc
        def read():
            for line in proc.stdout: self.responses.put(line)
            self.responses.put(None)
        threading.Thread(target=read,daemon=True).start()

    def recognize(self, image):
        if self.proc is None: self.start()
        with tempfile.TemporaryDirectory(prefix='cbt-ocr-') as folder:
            path = Path(folder)/'page.png'
            image.save(path)
            try:
                self.proc.stdin.write(str(path)+'\n');self.proc.stdin.flush()
                response = self.responses.get(timeout=90)
                if response is None: raise RuntimeError('Windows OCR worker exited')
                obj = json.loads(response)
                if 'error' in obj: raise RuntimeError(obj['error'])
                rows=[]
                for row in obj['rows']:
                    words = [dict(text=w['text'], box=[v/(image.width if i%2==0 else image.height) for i,v in enumerate(w['box'])]) for w in row['words']]
                    if words:
                        box=[min(w['box'][0] for w in words),min(w['box'][1] for w in words),max(w['box'][2] for w in words),max(w['box'][3] for w in words)]
                        rows.append(dict(text=row['text'],box=box,words=words,engine='windows-ko'))
                return rows
            except (queue.Empty, BrokenPipeError):
                self.close()
                raise RuntimeError('Windows OCR timed out; page not committed')

    def close(self):
        if self.proc:
            try: self.proc.stdin.close();self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired: self.proc.kill();self.proc.wait()
            self.proc=None
            self.responses=queue.Queue()


class Engines:
    def __init__(self, store, pdf_hash, pdf_path=None):
        self.store,self.pdf_hash=store,pdf_hash
        self.windows=WindowsOCR()
        self.cache_hits=0
        self.native_doc=None
        if pdf_path and importlib.util.find_spec('pymupdf'):
            try:
                import pymupdf
                self.native_doc=pymupdf.open(str(pdf_path))
            except Exception as err:self.store.put('native-backend-error',dict(error=str(err)))

    def rows(self, doc, n, width=1800, variant=0, force_ocr=False, engine='windows-ko', clip=None):
        revision='tesseract-lines-v3' if engine=='tesseract' else 'rows-v3'
        key = 'ocr:'+digest([self.pdf_hash,n,width,variant,force_ocr,engine,clip,revision])
        cached=self.store.get(key)
        if cached is not None:
            self.cache_hits+=1
            return cached
        exact=self.store.get('native-evidence:'+str(n))
        if exact is None and self.native_doc is not None:
            from .native_pdf import page_evidence
            try:
                exact=page_evidence(self.native_doc[n-1]);self.store.put('native-evidence:'+str(n),exact)
            except Exception as err:self.store.put('native-evidence-error:'+str(n),dict(error=str(err)))
        if exact and exact['nativeUsable'] and not force_ocr and clip is None:
            result=dict(rows=exact['rows'],engine='pymupdf',native=True,rotation=0)
            self.store.put(key,result)
            return result
        page=doc[n-1]
        try:
            try:rows=native(page)
            except Exception:rows=[]
        finally: page.close()
        if native_usable(rows) and not force_ocr and clip is None:
            result=dict(rows=rows,engine='pdfium',native=True,rotation=0)
        else:
            image=page_image(doc,n,width)
            if clip:
                from bank import crop_image
                image=crop_image(image,clip)
            # Windows OCR has a finite image dimension; cap working copies only.
            scale=min(1,4000/max(image.size),(12000000/(image.width*image.height))**.5)
            if scale<1:
                resized=image.resize((max(1,round(image.width*scale)),max(1,round(image.height*scale))),Image.Resampling.LANCZOS)
                image.close();image=resized
            prepared,angle=preprocess(image,variant)
            try:
                if engine=='tesseract': rows=self.tesseract(prepared)
                else: rows=self.windows.recognize(prepared)
            finally: prepared.close();image.close()
            if clip:
                x,y,r,b=clip
                for row in rows:
                    for obj in [row]+row.get('words',[]):
                        a,c,d,e=obj['box'];obj['box']=[x+a*(r-x),y+c*(b-y),x+d*(r-x),y+e*(b-y)]
            result=dict(rows=rows,engine=engine,native=False,rotation=angle)
        self.store.put(key,result)
        return result

    def tesseract(self,image):
        binary=tesseract_binary()
        if not binary: raise RuntimeError('Tesseract unavailable')
        import csv,io
        with tempfile.TemporaryDirectory(prefix='cbt-tess-') as folder:
            path=Path(folder)/'ocr.png';image.save(path)
            command=[binary,str(path),'stdout','-l','kor+eng','--oem','1','--psm','3']
            data=ROOT/'private/tools/tesseract/tessdata'
            if Path(binary).parent==data.parent:command+=['--tessdata-dir',str(data)]
            command+=['tsv']
            proc=subprocess.run(command,capture_output=True,timeout=90,env=dict(os.environ,OMP_THREAD_LIMIT='2'),
                                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if proc.returncode: raise RuntimeError(proc.stderr.decode('utf8',errors='replace')[:500])
            grouped={}
            # Tesseract emits literal quotes, not CSV-escaped strings. QUOTE_NONE
            # prevents one quote in a formula from swallowing following TSV rows.
            for w in csv.DictReader(io.StringIO(proc.stdout.decode('utf8')),delimiter='\t',quoting=csv.QUOTE_NONE):
                if w['text'].strip():
                    x,y,ww,hh=[int(w[k]) for k in ('left','top','width','height')]
                    key=tuple(w[k] for k in ('block_num','par_num','line_num'))
                    grouped.setdefault(key,[]).append(dict(text=w['text'],box=[x/image.width,y/image.height,(x+ww)/image.width,(y+hh)/image.height],score=float(w['conf'])))
            rows=[]
            for words in grouped.values():
                words.sort(key=lambda w:w['box'][0])
                rows.append(dict(text=' '.join(w['text'] for w in words),words=words,engine='tesseract',
                    box=[min(w['box'][0] for w in words),min(w['box'][1] for w in words),max(w['box'][2] for w in words),max(w['box'][3] for w in words)]))
            return rows

    def close(self):
        self.windows.close()
        if self.native_doc is not None:self.native_doc.close();self.native_doc=None
