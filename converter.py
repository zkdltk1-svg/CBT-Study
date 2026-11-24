import copy
import csv
import json
from pathlib import Path
import tkinter as tk
from tkinter import filedialog as fd, messagebox as mb, simpledialog as sd, ttk
from PIL import ImageTk
from bank import ROOT, checks, crop_image, detect, export, fingerprint, page_image, pdfium, project, question, save_json
import threading
import uuid
import queue

class Editor:
    def __init__(self,root):
        self.root=root
        self.doc=None
        self.running=False
        self.cancel=False
        self.proj=None
        self.idx=None
        self.vars={}
        root.title('자격증 기출 CBT · PDF 변환')
        root.geometry('1180x830')
        root.protocol('WM_DELETE_WINDOW',self.close)
        bar=ttk.Frame(root);bar.pack(fill='x')
        for title,fn in [('PDF 열기',self.open_pdf),('이어서 작업',self.resume),('중간 저장',self.save),('문제은행 ZIP',self.output),('정답표 CSV 연결',self.answers)]:
            ttk.Button(bar,text=title,command=lambda f=fn:self.guard(f)).pack(side='left')
        for title,fn in [('전체 자동 분석·변환',self.auto_convert),('교재 프로파일',self.profile_view),('프로파일 가져오기',self.profile_import),('프로파일 내보내기',self.profile_export)]:
            ttk.Button(bar,text=title,command=lambda f=fn:self.guard(f)).pack(side='left')
        layout=ttk.Panedwindow(root,orient='horizontal');layout.pack(fill='both',expand=True)
        left=ttk.Frame(layout);rail=ttk.Frame(layout);layout.add(left,weight=3);layout.add(rail,weight=1)
        self.canvas=tk.Canvas(left,bg='#e8eae6');self.canvas.pack(fill='both',expand=True)
        self.canvas.bind('<Configure>',lambda e:self.paint())
        self.canvas.bind('<ButtonPress-1>',self.down);self.canvas.bind('<B1-Motion>',self.move);self.canvas.bind('<ButtonRelease-1>',self.up)
        nav=ttk.Frame(left);nav.pack(fill='x')
        self.pg=tk.IntVar(value=1)
        for label,fn in [('이전',lambda:self.goto(self.pg.get()-1)),('이동',lambda:self.goto(self.pg.get())),('다음',lambda:self.goto(self.pg.get()+1))]:
            if label=='이동':ttk.Entry(nav,textvariable=self.pg,width=6).pack(side='left')
            ttk.Button(nav,text=label,command=lambda f=fn:self.guard(f)).pack(side='left')
        self.mode=tk.StringVar(value='새 문제')
        ttk.Combobox(nav,textvariable=self.mode,state='readonly',width=14,values=['새 문제','문제 영역 교체','문제 이어 붙이기','해설 영역 교체','해설 이어 붙이기']).pack(side='left')
        ttk.Label(rail,text='드래그로 영역 지정 · 좌표는 자동 저장').pack()
        for key,label,default in [('certificate','자격증','소방설비기사(전기)'),('year','연도',''),('round','회차',''),('subject','과목',''),('number','문항 번호','1'),('bookPage','책 쪽수',''),('count','선택지 수','4'),('answer','정답 번호(쉼표 구분)',''),('source','정답 출처 PDF 쪽','')]:
            line=ttk.Frame(rail);line.pack(fill='x')
            ttk.Label(line,text=label,width=20).pack(side='left')
            v=tk.StringVar(value=default);self.vars[key]=v;ttk.Entry(line,textvariable=v,width=19).pack(side='left')
        for key,label,choices in [('type','문항 유형',['choice','written','calculation']),('kind','정답 방식',['unknown','single','multiple','all','none','self'])]:
            row=ttk.Frame(rail);row.pack(fill='x');ttk.Label(row,text=label,width=20).pack(side='left')
            names={'choice':'객관식','written':'서술형','calculation':'계산형','unknown':'미확정','single':'단일 정답','multiple':'복수 정답 인정','all':'모두 정답','none':'정답 없음','self':'자기 채점'}
            v=tk.StringVar(value=choices[0]);self.vars[key]=v
            box=ttk.Combobox(row,values=[names[c] for c in choices],state='readonly',width=16);box.current(0);box.pack(side='left')
            box.bind('<<ComboboxSelected>>',lambda e,b=box,c=choices,var=v:var.set(c[b.current()]))
            v.trace_add('write',lambda *_,b=box,c=choices,var=v:b.current(c.index(var.get())))
        for title,fn in [('문항 수정 저장',lambda:self.update(False)),('원문 대조 완료 · 사용 가능',lambda:self.update(True)),('현재 문항 추출 미리보기',self.preview),('잘못 탐지된 문항 삭제',self.delete)]:
            ttk.Button(rail,text=title,command=lambda f=fn:self.guard(f)).pack(fill='x')
        self.only=tk.BooleanVar();ttk.Checkbutton(rail,text='검토 대기만',variable=self.only,command=self.refresh).pack()
        self.list=tk.Listbox(rail,height=7,exportselection=False);self.list.pack(fill='both',expand=True);self.list.bind('<<ListboxSelect>>',self.select)
        controls=ttk.Frame(rail);controls.pack(fill='x')
        self.first=tk.IntVar(value=1);self.last=tk.IntVar(value=1);self.cols=tk.IntVar(value=2)
        for name,v in [('시작',self.first),('끝',self.last),('단',self.cols)]:
            ttk.Label(controls,text=name).pack(side='left');ttk.Entry(controls,width=5,textvariable=v).pack(side='left')
        for title,fn in [('범위 자동 탐지',self.scan),('현재 문항 좌표 규칙을 범위에 반복',self.repeat)]:
            ttk.Button(rail,text=title,command=lambda f=fn:self.guard(f)).pack(fill='x')
        ttk.Button(rail,text='탐지 중단 (현재 페이지 후 저장)',command=lambda:setattr(self,'cancel',True)).pack(fill='x')
        ttk.Button(rail,text='탐지되지 않은 페이지 확인',command=lambda:self.guard(self.unrecognized)).pack(fill='x')
        self.status=tk.StringVar(value='PDF 또는 저장한 작업을 여세요.');ttk.Label(root,textvariable=self.status).pack(fill='x')
        self.progress=ttk.Progressbar(root,mode='determinate');self.progress.pack(fill='x')

    def guard(self,fn):
        try:
            if self.running:raise ValueError('진행 중인 작업을 먼저 중단하세요.')
            fn()
        except Exception as err:mb.showerror('처리 실패',str(err))

    def close(self):
        if self.running:
            self.cancel=True
            self.status.set('현재 페이지 체크포인트를 저장한 후 종료합니다.')
            self.root.after(200,self.close)
            return
        if self.proj:self.save()
        if self.doc:self.doc.close();self.doc=None
        self.root.destroy()

    def meta(self):
        return {k:self.vars[k].get().strip() for k in ['certificate','year','round','subject']}

    def open_pdf(self):
        path=fd.askopenfilename(initialdir=ROOT/'private/input',filetypes=[('PDF','*.pdf')])
        if not path:return
        self.proj=project(Path(path));self.file=ROOT/'private/work'/(self.proj['id']+'.json');self.load()

    def resume(self):
        path=fd.askopenfilename(initialdir=ROOT/'private/work',filetypes=[('저장한 작업','*.json')])
        if not path:return
        obj=json.loads(Path(path).read_text(encoding='utf8'))
        if not Path(obj['pdf']).is_file():
            obj['pdf']=fd.askopenfilename(filetypes=[('원본 PDF','*.pdf')])
        if fingerprint(obj['pdf'])!=obj['pdfId']:raise ValueError('저장된 원본 PDF 식별값과 다릅니다.')
        self.file=Path(path);self.proj=obj;self.load()

    def load(self):
        if self.doc:self.doc.close()
        self.doc=pdfium.PdfDocument(self.proj['pdf']);self.idx=None
        settings=self.proj.get('settings',{})
        for k,v in settings.get('meta',{}).items():self.vars[k].set(v)
        self.cols.set(settings.get('cols',2));self.first.set(min(len(self.doc),self.proj['cursor']));self.last.set(settings.get('last',self.first.get()))
        self.goto(self.first.get());self.refresh();self.save()

    def save(self):
        if not self.proj:return
        self.file.parent.mkdir(parents=True,exist_ok=True)
        self.proj['settings']=dict(meta=self.meta(),cols=self.cols.get(),last=self.last.get())
        save_json(self.file,self.proj);self.status.set('저장 완료 · '+self.file.name)

    def goto(self,n):
        if not self.doc:return
        self.pg.set(max(1,min(len(self.doc),n)));self.img=page_image(self.doc,self.pg.get(),1450);self.paint()

    def paint(self):
        if not hasattr(self,'img'):return
        im=self.img.copy();im.thumbnail((max(1,self.canvas.winfo_width()),max(1,self.canvas.winfo_height())))
        self.display=ImageTk.PhotoImage(im);self.w,self.h=im.size;self.canvas.delete('all');self.canvas.create_image(0,0,image=self.display,anchor='nw')
        if self.idx is not None:
            q=self.proj['questions'][self.idx]
            for field,color in [('areas','#007b65'),('solutions','#ba5327')]:
                for p,(a,b,c,d) in q[field]:
                    if p==self.pg.get():self.canvas.create_rectangle(a*self.w,b*self.h,c*self.w,d*self.h,outline=color,width=2)

    def down(self,e):
        self.start=(e.x,e.y)
    def move(self,e):
        if not hasattr(self,'start'):return
        self.canvas.delete('rubber');self.canvas.create_rectangle(*self.start,e.x,e.y,outline='#1975b9',tags='rubber')
    def up(self,e):
        if self.doc and hasattr(self,'start'):self.guard(lambda:self.rectangle(e))
    def rectangle(self,e):
        x,y=self.start;a,b=sorted([max(0,min(1,x/self.w)),max(0,min(1,e.x/self.w))]);c,d=sorted([max(0,min(1,y/self.h)),max(0,min(1,e.y/self.h))])
        if b-a<.01 or d-c<.01:return
        area=[self.pg.get(),[a,c,b,d]];m=self.mode.get()
        if m=='새 문제':
            q=question(int(self.vars['number'].get()),area,self.meta())
            self.proj['questions'].append(q);self.idx=len(self.proj['questions'])-1
        else:
            q=self.selected();field='solutions' if m.startswith('해설') else 'areas'
            if '교체' in m:q[field]=[area]
            else:q[field].append(area)
            q['page']=q['areas'][0][0];q['rev']+=1;q['status']='review';q['text']=''
        self.save();self.refresh();self.paint()
    def selected(self):
        if self.idx is None:raise ValueError('목록에서 문항을 선택하세요.')
        return self.proj['questions'][self.idx]
    def refresh(self):
        self.list.delete(0,'end');self.visible=[]
        if not self.proj:return
        for i,q in enumerate(self.proj['questions']):
            if self.only.get() and q['status']=='ready':continue
            self.visible.append(i);self.list.insert('end',f"{q['page']}쪽 · {q['number']}번 · "+{'extracted':'추출 완료','review':'검토 필요','ready':'사용 가능'}[q['status']])
            if self.idx==i:self.list.selection_set('end')
    def select(self,e=None):
        if not self.list.curselection():return
        self.idx=self.visible[self.list.curselection()[0]];q=self.selected()
        for k in ['certificate','year','round','subject','number','bookPage','type']:self.vars[k].set(q[k])
        self.vars['kind'].set(q['answer']['kind']);self.vars['answer'].set(','.join(map(str,q['answer']['ids'])));self.vars['source'].set(q['answer']['page'] or '');self.vars['count'].set(len(q['options']))
        self.goto(q['page']);self.status.set(' · '.join(q['reasons']+checks(q)) or '문제·해설 영역을 확인하세요.')
    def update(self,approve):
        original=self.selected();q=copy.deepcopy(original);v=lambda k:self.vars[k].get().strip()
        q.update(self.meta(),number=int(v('number')),bookPage=v('bookPage'),type=v('type'))
        q['options']=list(range(1,int(v('count'))+1)) if q['type']=='choice' else []
        q['answer']=dict(kind=v('kind'),ids=[int(i.strip()) for i in v('answer').split(',') if i.strip()],page=int(v('source')) if v('source') else None)
        issues=checks(q)
        if q['answer']['page'] and q['answer']['page'] not in [p for p,_ in q['solutions']]:issues.append('정답 출처 페이지를 해설 영역에 추가하세요.')
        if approve and issues:raise ValueError(' / '.join(issues))
        q.update(reasons=[] if approve else issues,status='ready' if approve else 'review',rev=q['rev']+1)
        if self.proj.get('profilePath'):
            from v2.pipeline import record_correction
            q['manualEdited']=True
            if approve:
                q.setdefault('provenance',{}).update(boundaryVerified=True,answerVerified=True,choicesObserved=q['options'])
            record_correction(Path(self.proj['profilePath']).parent,original,q)
        self.proj['questions'][self.idx]=q;self.save();self.refresh()

    def auto_convert(self):
        if not self.proj:raise ValueError('먼저 PDF 파일을 선택하세요.')
        from v2.pipeline import Job
        self.save();self.running=True;self.cancel=False
        events=queue.Queue();pdf=self.proj['pdf']
        def work():
            try:
                job=Job(pdf,progress=lambda obj:events.put(('progress',obj)),cancel=lambda:self.cancel)
                result=job.run(retry=True)
                events.put(('done',(result,job.path)))
            except Exception as err:events.put(('error',str(err)))
        threading.Thread(target=work,daemon=True).start()
        def poll():
            try:
                while True:
                    kind,value=events.get_nowait()
                    if kind=='progress':
                        self.progress.configure(maximum=max(1,value['totalPages']),value=value['page'])
                        eta='계산 중' if value['etaSeconds'] is None else str(round(value['etaSeconds']))+'초'
                        self.status.set(f"{value['stage']} · {value['page']}/{value['totalPages']}쪽 · 추출 {value['questions']} · 자동 승인 {value['approved']} · 재처리 {value['reprocessing']} · 보류 {value['unresolved']} · 경과 {round(value['elapsedSeconds'])}초 · 남은 시간 {eta}"+((' · '+value['error']) if value['error'] else ''))
                    elif kind=='error':
                        self.running=False;mb.showerror('자동 변환 실패',value);return
                    else:
                        self.running=False;self.proj,self.file=value;self.load()
                        self.status.set(('중단 · 이어서 작업 후 자동 변환으로 재개' if self.cancel else '변환 종료 · 검증 통과 문항만 학습에 사용. 미확정 문항 및 회차별 ZIP: ')+str(self.file.parent))
                        return
            except queue.Empty:pass
            self.root.after(150,poll)
        poll()

    def profile_path(self):
        if not self.proj or not self.proj.get('profilePath'):raise ValueError('전체 자동 분석을 먼저 실행하세요.')
        return Path(self.proj['profilePath'])

    def profile_view(self):
        path=self.profile_path();win=tk.Toplevel(self.root);win.title('교재 프로파일 · JSON 편집')
        text=tk.Text(win,width=100,height=35);text.pack(fill='both',expand=True);text.insert('1.0',path.read_text(encoding='utf8'))
        def commit():
            try:
                if self.running:raise ValueError('변환을 중단한 후 프로파일을 저장하세요.')
                from v2.profiles import save_profile
                obj=json.loads(text.get('1.0','end'))
                if obj['pdfId']!=self.proj['pdfId']:raise ValueError('원본 식별값 변경 금지')
                previous=json.loads(path.read_text(encoding='utf8'))
                obj['version']=previous['version']+1
                obj['history'].append(dict(cause='manual-profile-edit',fromVersion=previous['version'],validated=False))
                save_profile(path,obj);win.destroy()
            except Exception as err:mb.showerror('프로파일 저장 실패',str(err))
        ttk.Button(win,text='검증 후 새 버전 저장',command=commit).pack()

    def profile_export(self):
        path=self.profile_path();target=fd.asksaveasfilename(defaultextension='.json',filetypes=[('교재 프로파일','*.json')])
        if target:save_json(target,json.loads(path.read_text(encoding='utf8')))

    def profile_import(self):
        path=self.profile_path();source=fd.askopenfilename(filetypes=[('교재 프로파일','*.json')])
        if not source:return
        from v2.profiles import save_profile,validate_profile
        candidate=validate_profile(json.loads(Path(source).read_text(encoding='utf8')))
        current=json.loads(path.read_text(encoding='utf8'))
        if candidate['styleFingerprint']!=current['styleFingerprint']:raise ValueError('편집 구조가 달라 프로파일을 재사용할 수 없습니다.')
        current['rules']=candidate['rules'];current['version']+=1
        current['history'].append(dict(cause='profile-import',sourceHash=candidate['pdfId'],validated=False))
        save_profile(path,current)

    def delete(self):
        self.selected()
        if mb.askyesno('삭제','선택한 추출 문항을 작업에서 삭제할까요?'):
            self.proj['questions'].pop(self.idx);self.idx=None;self.save();self.refresh();self.paint()

    def preview(self):
        q=self.selected();win=tk.Toplevel(self.root);win.title('문제 · 해설 미리보기')
        canvas=tk.Canvas(win,width=680,height=650);scroll=ttk.Scrollbar(win,orient='vertical',command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set);scroll.pack(side='right',fill='y');canvas.pack(fill='both',expand=True)
        y=0;win.images=[]
        for f,label in [('areas','문제'),('solutions','해설')]:
            canvas.create_text(5,y,anchor='nw',text=label);y+=24
            for p,box in q[f]:
                im=crop_image(page_image(self.doc,p),box);im.thumbnail((650,900));photo=ImageTk.PhotoImage(im);win.images.append(photo)
                canvas.create_image(0,y,anchor='nw',image=photo);y+=im.height+8
        canvas.configure(scrollregion=(0,0,675,y))

    def page_range(self):
        if not self.doc or not 1<=self.first.get()<=self.last.get()<=len(self.doc) or self.cols.get() not in (1,2):raise ValueError('페이지 범위 또는 단 설정 오류')
        return range(self.first.get(),self.last.get()+1)

    def repeat(self):
        q=self.selected();pages=self.page_range()
        if any(p!=q['page'] for p,_ in q['areas']+q['solutions']):raise ValueError('한 페이지에 구성된 문항의 규칙을 선택하세요.')
        for p in pages:
            if p==q['page']:continue
            new=copy.deepcopy(q);new.update(id=str(uuid.uuid4()),rev=1,number=int(q['number'])+p-q['page'],page=p,bookPage='',text='',status='review',reasons=['반복 규칙 · 경계와 정답 확인'],answer=dict(kind='unknown',ids=[],page=None))
            for f in ['areas','solutions']:new[f]=[[p,box] for _,box in q[f]]
            self.proj['questions'].append(new)
        self.save();self.refresh()

    def scan(self):
        pages=iter(self.page_range());meta=self.meta();cols=self.cols.get();kind=self.vars['type'].get();self.running=True;self.cancel=False
        def step():
            n=next(pages,None)
            if n is None or self.cancel:
                self.running=False;self.save();self.refresh();return
            self.status.set(f'{n} / {self.last.get()}쪽 탐지 중');result=[]
            def work():
                try:
                    with pdfium.PdfDocument(self.proj['pdf']) as doc:result.append(detect(doc,n,cols,meta,self.proj['questions']))
                except Exception as err:result.append(err)
            thread=threading.Thread(target=work,daemon=True);thread.start()
            def poll():
                if thread.is_alive():self.root.after(120,poll);return
                if isinstance(result[0],Exception):
                    self.running=False;mb.showerror('탐지 실패',str(result[0]));return
                existing={(q['page'],q['number'],q['subject'],q['round'],q['year']) for q in self.proj['questions']}
                for q in result[0]:
                    if kind!='choice':q.update(type=kind,options=[],status='review',answer=dict(kind='unknown',ids=[],page=None),reasons=['원문 답안 확인 필요'])
                    if (n,q['number'],q['subject'],q['round'],q['year']) not in existing:self.proj['questions'].append(q)
                if not result[0]:self.proj.setdefault('unrecognizedPages',[]).append(n)
                self.proj['cursor']=n+1;self.first.set(min(n+1,self.last.get()));self.save();self.refresh();self.root.after(1,step)
            poll()
        step()

    def unrecognized(self):
        pages=self.proj.get('unrecognizedPages',[])
        if not pages:
            mb.showinfo('미탐지 페이지','기록된 미탐지 페이지가 없습니다.');return
        n=sd.askinteger('미탐지 페이지','탐지되지 않은 쪽: '+', '.join(map(str,sorted(set(pages))[:80]))+'\n확인할 PDF 페이지',initialvalue=pages[0],minvalue=1,maxvalue=len(self.doc))
        if n:self.goto(n)

    def answers(self):
        path=fd.askopenfilename(filetypes=[('정답 CSV','*.csv')])
        if not path:return
        keys=('year','round','subject','number')
        with open(path,encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
        changes=[]
        for r in rows:
            hits=[q for q in self.proj['questions'] if all(str(q[k])==r[k].strip() for k in keys) and q['certificate']==r['certificate']]
            if len(hits)!=1:raise ValueError('회차·과목·번호 대응 실패: '+str(tuple(r[k] for k in keys)))
            if not 1<=int(r['page'])<=len(self.doc):raise ValueError('출처 페이지 범위 오류')
            if any(q is hits[0] for q,_ in changes):raise ValueError('정답표 중복 행')
            changes.append((hits[0],dict(kind=r['kind'],ids=[int(i) for i in r['ids'].split('|') if i],page=int(r['page']))))
        for q,a in changes:q.update(answer=a,status='review',rev=q['rev']+1,reasons=['정답표 원문 대조 필요'])
        self.save();self.refresh()
    def output(self):
        if not self.proj:return
        path=fd.asksaveasfilename(initialdir=ROOT/'private/work',defaultextension='.zip',filetypes=[('문제은행','*.zip')])
        if path:
            self.proj['version']+=1
            try:result=export(self.proj,path)
            except Exception:
                self.proj['version']-=1;raise
            self.save();self.status.set('ZIP 저장 · 사용 가능 '+str(sum(q['status']=='ready' for q in result['questions']))+'문항')

if __name__=='__main__':
    root=tk.Tk();Editor(root);root.mainloop()
