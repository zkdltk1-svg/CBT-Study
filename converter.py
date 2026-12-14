import copy
import csv
import json
import os
from pathlib import Path
import tkinter as tk
from tkinter import filedialog as fd, messagebox as mb, simpledialog as sd, ttk
from PIL import ImageTk
from bank import ROOT, checks, export, jpg_project, open_document, page_image, project, question, save_json
from bank import review_fingerprint, verify_crops, verify_project, verified_pdf
import threading
import uuid
import queue
import review_workflow as review
from bank import require_review

class Editor:
    def __init__(self,root):
        self.root=root
        self.doc=None
        self.running=False
        self.cancel=False
        self.proj=None
        self.idx=None
        self.vars={}
        self.last_jpg_result = None
        self.build_interface()

    def build_interface(self):
        root = self.root
        root.title('CBT Study · 문제은행 변환기')
        root.geometry('1200x820')
        root.minsize(880, 680)
        root.configure(background='#f2f5f8')
        root.protocol('WM_DELETE_WINDOW', self.close)
        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('.', font=('맑은 고딕', 10), background='#f2f5f8', foreground='#202e40')
        style.configure('Card.TFrame', background='white')
        style.configure('Card.TLabel', background='white')
        style.configure('Title.TLabel', font=('맑은 고딕', 19, 'bold'))
        style.configure('Section.TLabel', font=('맑은 고딕', 11, 'bold'), background='white')
        style.configure('Muted.TLabel', foreground='#52637a')
        style.configure('TButton', padding=(10, 6))
        style.configure('Primary.TButton', background='#155774', foreground='white')
        style.map('Primary.TButton', background=[('disabled', '#e0e7ee'), ('active', '#216a88')],
                  foreground=[('disabled', '#66758a')])
        style.configure('TNotebook.Tab', padding=(12, 5))

        menu = tk.Menu(root)
        file_menu = tk.Menu(menu, tearoff=False)
        for label, fn in [('JPG 폴더 열기', self.open_jpg), ('PDF 열기', self.open_pdf),
                          ('이어서 작업', self.resume), ('작업 저장', self.save),
                          ('검토 목록 및 발행', self.open_review),
                          ('최근 JPG 결과 폴더', self.open_jpg_result)]:
            file_menu.add_command(label=label, command=lambda f=fn: self.guard(f))
        menu.add_cascade(label='파일', menu=file_menu)
        tools = tk.Menu(menu, tearoff=False)
        for label, fn in [('정답표 CSV 연결', self.answers), ('교재 프로파일 편집', self.profile_view),
                          ('프로파일 가져오기', self.profile_import), ('프로파일 내보내기', self.profile_export),
                          ('현재 문항 영역 규칙 저장', self.export_layout),
                          ('영역 규칙을 지정 범위에 적용', self.import_layout),
                          ('캐시 없이 지정 범위 새로 탐지', lambda: self.scan(fresh=True)),
                          ('미탐지 페이지 확인', self.unrecognized)]:
            tools.add_command(label=label, command=lambda f=fn: self.guard(f))
        tools.add_separator()
        tools.add_command(label='탐지 중단', command=lambda: setattr(self, 'cancel', True))
        menu.add_cascade(label='도구', menu=tools)
        root.configure(menu=menu)

        header = ttk.Frame(root, padding=(20, 12, 20, 10))
        header.pack(fill='x')
        ttk.Label(header, text='문제은행 변환기', style='Title.TLabel').pack(anchor='w')
        self.source_title = tk.StringVar(value='원본을 선택하세요')
        ttk.Label(header, textvariable=self.source_title, style='Muted.TLabel').pack(anchor='w', pady=(3, 9))
        actions = ttk.Frame(header)
        actions.pack(fill='x')
        self.jpg_button = self.button(actions, '1. JPG 폴더 열기', self.open_jpg, primary=True)
        self.jpg_button.pack(side='left')
        self.button(actions, 'PDF 열기', self.open_pdf).pack(side='left', padx=(5, 0))
        self.button(actions, '이어서 작업', self.resume).pack(side='left', padx=(5, 12))
        self.analyze_button = self.button(actions, '2. 자동 분석', self.auto_convert, primary=True)
        self.analyze_button.pack(side='left')
        self.review_button = self.button(actions, '3. 검토 목록·발행', self.open_review)
        self.review_button.pack(side='left', padx=(5, 0))
        self.export_button = self.button(actions, '개별 ZIP 저장', self.output)
        self.export_button.pack(side='right')

        layout = ttk.Panedwindow(root, orient='horizontal')
        layout.pack(fill='both', expand=True, padx=20)
        left = ttk.Frame(layout, style='Card.TFrame', padding=10)
        rail = ttk.Frame(layout, style='Card.TFrame', padding=12, width=355)
        layout.add(left, weight=3)
        layout.add(rail, weight=1)
        ttk.Label(left, text='원본 미리보기', style='Section.TLabel').pack(anchor='w', pady=(0, 7))
        self.canvas = tk.Canvas(left, bg='#e5ebf1', highlightthickness=0, width=440, height=260)
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Configure>', lambda e: self.paint())
        self.canvas.bind('<ButtonPress-1>', self.down)
        self.canvas.bind('<B1-Motion>', self.move)
        self.canvas.bind('<ButtonRelease-1>', self.up)
        nav = ttk.Frame(left, style='Card.TFrame')
        nav.pack(fill='x', pady=(7, 0))
        self.pg = tk.IntVar(value=1)
        self.page_total = tk.StringVar(value='/ — 쪽')
        self.button(nav, '이전 쪽', lambda: self.goto(self.pg.get()-1)).pack(side='left')
        entry = ttk.Entry(nav, textvariable=self.pg, width=5, justify='center')
        entry.pack(side='left', padx=(6, 2))
        entry.bind('<Return>', lambda e: self.guard(lambda: self.goto(self.pg.get())))
        ttk.Label(nav, textvariable=self.page_total, style='Card.TLabel').pack(side='left', padx=(0, 6))
        self.button(nav, '이동', lambda: self.goto(self.pg.get())).pack(side='left')
        self.button(nav, '다음 쪽', lambda: self.goto(self.pg.get()+1)).pack(side='left', padx=(5, 0))
        self.mode = tk.StringVar(value='보기만')
        self.mode_picker = ttk.Combobox(nav, textvariable=self.mode, state='readonly', width=17,
            values=['보기만', '새 문제', '문제 영역 교체', '문제 이어 붙이기', '해설 영역 교체', '해설 이어 붙이기'])
        self.mode_picker.pack(side='right')

        ttk.Label(rail, text='3. 문항 검토', style='Section.TLabel').pack(anchor='w')
        self.counts = tk.StringVar(value='분석하면 이곳에 문항이 표시됩니다.')
        ttk.Label(rail, textvariable=self.counts, style='Card.TLabel').pack(anchor='w', pady=(3, 5))
        filters = ttk.Frame(rail, style='Card.TFrame')
        filters.pack(fill='x')
        self.only = tk.BooleanVar()
        ttk.Checkbutton(filters, text='검토 대기만', variable=self.only, command=self.refresh).pack(side='left')
        self.button(filters, '다음 검토 문항', self.next_review).pack(side='right')
        listing = ttk.Frame(rail, style='Card.TFrame')
        listing.pack(fill='both', expand=True, pady=(5, 9))
        scrollbar = ttk.Scrollbar(listing)
        scrollbar.pack(side='right', fill='y')
        self.list = tk.Listbox(listing, height=6, width=34, exportselection=False, relief='flat',
                               borderwidth=0, highlightthickness=1, highlightbackground='#d6dee8',
                               font=('맑은 고딕', 10), selectbackground='#155774', activestyle='none',
                               yscrollcommand=scrollbar.set)
        self.list.pack(side='left', fill='both', expand=True)
        scrollbar.configure(command=self.list.yview)
        self.list.bind('<<ListboxSelect>>', self.select)

        tabs = ttk.Notebook(rail)
        tabs.pack(fill='x')
        review, detail, batch = (ttk.Frame(tabs, padding=8) for _ in range(3))
        for pane, title in ((review, '검토'), (detail, '문항 정보'), (batch, '범위 탐지')):
            tabs.add(pane, text=title)
        for key, label, default in [('subject', '과목', ''), ('answer', '정답 번호', ''), ('source', '정답 출처 쪽', '')]:
            self.field(review, key, label, default)
        self.option(review, 'kind', '정답 방식', {'unknown':'미확정','single':'단일 정답','multiple':'복수 정답 인정',
                                                  'all':'모두 정답','none':'정답 없음','self':'자기 채점'})
        for key, label, default in [('certificate','자격증','소방설비기사(전기)'), ('year','연도',''), ('round','회차',''),
                                    ('number','문항 번호','1'), ('bookPage','책 쪽수',''), ('count','선택지 수','4')]:
            self.field(detail, key, label, default)
        self.option(detail, 'type', '문항 유형', {'choice':'객관식','written':'서술형','calculation':'계산형'})
        self.first = tk.IntVar(value=1)
        self.last = tk.IntVar(value=1)
        self.cols = tk.IntVar(value=2)
        settings = ttk.Frame(batch)
        settings.pack(fill='x')
        for name, var in [('시작 쪽', self.first), ('끝 쪽', self.last), ('단', self.cols)]:
            ttk.Label(settings, text=name).pack(side='left')
            ttk.Entry(settings, width=4, textvariable=var).pack(side='left', padx=(3, 8))
        self.button(batch, '지정 범위 탐지', self.scan).pack(fill='x', pady=(8, 4))
        self.button(batch, '현재 영역 규칙을 범위에 반복', self.repeat).pack(fill='x')
        self.button(batch, '현재 페이지 처리 후 탐지 중단', lambda: setattr(self,'cancel',True), guarded=False).pack(fill='x', pady=(4, 0))
        edit = ttk.Frame(rail, style='Card.TFrame')
        edit.pack(fill='x', pady=(8, 5))
        self.review_buttons = []
        for label, fn in [('미리보기', self.preview), ('수정 저장', lambda: self.update(False)), ('삭제', self.delete)]:
            button = self.button(edit, label, fn)
            button.pack(side='left', padx=(0, 4))
            self.review_buttons.append(button)
        approve = self.button(rail, '원문 대조 완료 · 사용 가능', lambda: self.update(True), primary=True)
        approve.pack(fill='x')
        self.review_buttons.append(approve)

        footer = ttk.Frame(root, padding=(20, 7, 20, 10))
        footer.pack(fill='x')
        self.status = tk.StringVar(value='JPG 폴더, PDF 또는 저장한 작업을 여세요.')
        self.status_label = ttk.Label(footer, textvariable=self.status, style='Muted.TLabel', wraplength=820)
        self.status_label.pack(fill='x')
        footer.bind('<Configure>', lambda e: self.status_label.configure(wraplength=max(300, e.width-40)))
        self.progress = ttk.Progressbar(footer, mode='determinate')
        self.progress.pack(fill='x', pady=(4, 0))
        self.refresh()

    def button(self, parent, text, fn, *, primary=False, guarded=True):
        return ttk.Button(parent, text=text, command=(lambda: self.guard(fn)) if guarded else fn,
                          style='Primary.TButton' if primary else 'TButton')

    def field(self, parent, key, label, default):
        row = ttk.Frame(parent)
        row.pack(fill='x', pady=1)
        ttk.Label(row, text=label, width=12).pack(side='left')
        self.vars[key] = tk.StringVar(value=default)
        ttk.Entry(row, textvariable=self.vars[key], width=16).pack(side='left', fill='x', expand=True)

    def option(self, parent, key, label, names):
        row = ttk.Frame(parent)
        row.pack(fill='x', pady=1)
        ttk.Label(row, text=label, width=12).pack(side='left')
        choices = list(names)
        var = self.vars[key] = tk.StringVar(value=choices[0])
        box = ttk.Combobox(row, values=list(names.values()), state='readonly', width=16)
        box.current(0)
        box.pack(side='left', fill='x', expand=True)
        box.bind('<<ComboboxSelected>>', lambda e: var.set(choices[box.current()]))
        var.trace_add('write', lambda *_: box.current(choices.index(var.get())))

    def ensure_saved_fields(self):
        if not self.proj:
            raise ValueError('변환 작업을 먼저 여세요.')
        if self.idx in self.visible:
            q = self.selected()
            saved = {k: q[k] for k in ('certificate', 'year', 'round', 'subject', 'number', 'bookPage', 'type')}
            saved.update(count=len(q['options']), kind=q['answer']['kind'], source=q['answer']['page'] or '',
                         answer=','.join(map(str,q['answer']['ids'])))
            if any(str(value) != self.vars[key].get().strip() for key, value in saved.items()):
                raise ValueError('현재 문항을 수정 저장하거나 검토 완료한 뒤 이동하세요.')
    def next_review(self):
        if not self.proj:
            return
        self.ensure_saved_fields()
        pending = [i for i in self.visible if self.proj['questions'][i]['status'] != 'ready']
        if not pending:
            self.status.set('검토 대기 문항이 없습니다.')
            return
        target = next((i for i in pending if self.idx is None or i > self.idx), pending[0])
        self.show_item(target)

    def open_review(self):
        self.ensure_saved_fields()
        from review_ui import ReviewWindow
        return ReviewWindow(self)

    def show_item(self, target):
        if target not in self.visible:
            self.only.set(False)
            self.refresh()
        position = self.visible.index(target)
        self.list.selection_clear(0,'end')
        self.list.selection_set(position)
        self.list.see(position)
        self.select()

    def choose_sitting(self, matches):
        dialog = tk.Toplevel(self.root)
        dialog.title('변환할 회차')
        dialog.transient(self.root)
        dialog.resizable(False, False)
        frame = ttk.Frame(dialog, padding=16)
        frame.pack(fill='both', expand=True)
        ttk.Label(frame, text='분석할 회차를 선택하세요.').pack(anchor='w')
        names = [f"{exam['year']}년 · 제{exam['roundPrinted']}회" for _, exam, _ in matches]
        box = ttk.Combobox(frame, values=names, state='readonly', width=28)
        box.current(0)
        box.pack(fill='x', pady=(8, 12))
        selected = []

        def accept():
            if box.current() >= 0:
                selected.append(matches[box.current()])
                dialog.destroy()

        actions = ttk.Frame(frame)
        actions.pack(fill='x')
        self.button(actions, '취소', dialog.destroy, guarded=False).pack(side='left')
        self.button(actions, '분석 시작', accept, primary=True, guarded=False).pack(side='right')
        dialog.bind('<Escape>', lambda e: dialog.destroy())
        dialog.bind('<Return>', lambda e: accept())
        dialog.grab_set()
        box.focus_set()
        self.root.wait_window(dialog)
        return selected[0] if selected else None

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
        if path:
            self.prepare_document(project(Path(path)))

    def open_jpg(self):
        folder=fd.askdirectory(initialdir=ROOT/'private/input',mustexist=True)
        if folder:
            self.prepare_document(None,folder=folder)

    def resume(self):
        path=fd.askopenfilename(initialdir=ROOT/'private/work',filetypes=[('저장한 작업','*.json')])
        if not path:
            return
        obj=json.loads(Path(path).read_text(encoding='utf8'))
        if obj.get('sourceType')=='jpg':
            if not Path(obj['jpgRoot']).is_dir():
                folder=fd.askdirectory(title='원본 JPG 폴더 다시 선택',mustexist=True)
                if not folder:
                    return
                obj['jpgRoot']=str(Path(folder).resolve())
        elif not Path(obj['pdf']).is_file():
            source=fd.askopenfilename(filetypes=[('원본 PDF','*.pdf')])
            if not source:
                return
            obj['pdf']=str(Path(source).resolve())
        self.prepare_document(obj,Path(path))

    def prepare_document(self, obj, saved=None, folder=None):
        """Keep the currently open editor and its file intact until verification succeeds."""
        self.running=True
        self.cancel=False
        self.status.set('원본 파일과 작업 기록을 확인하고 있습니다.')
        events=queue.Queue()

        def progress(page,total):
            if self.cancel:
                raise InterruptedError('원본 확인을 중단했습니다.')
            if page%10==0 or page==total:
                events.put(('progress',(page,total)))

        def work():
            try:
                incoming=jpg_project(folder) if folder else obj
                if incoming.get('format')!=1 or not isinstance(incoming.get('questions'),list):
                    raise ValueError('변환기 작업 파일을 선택하세요.')
                verify_project(incoming,progress)
                events.put(('ready',incoming))
            except Exception as exc:
                events.put(('error',str(exc)))

        def poll():
            try:
                while True:
                    state,value=events.get_nowait()
                    if state=='progress':
                        page,total=value
                        self.progress.configure(maximum=total,value=page)
                        self.status.set(f'JPG 원본 확인 중 · {page} / {total}쪽')
                        continue
                    self.running=False
                    if self.cancel:
                        self.status.set('원본 확인 중단 · 기존 작업 유지')
                        return
                    try:
                        if state=='error':
                            raise ValueError(value)
                        self.accept_document(value,saved)
                    except Exception as exc:
                        self.status.set('불러오기 실패 · 원본과 저장본을 확인하세요.')
                        mb.showerror('불러오기 실패',str(exc))
                    return
            except queue.Empty:
                self.root.after(80,poll)
        threading.Thread(target=work,daemon=True).start()
        poll()

    def accept_document(self,obj,saved):
        path=saved or ROOT/'private/work'/(obj['id']+'.json')
        doc=open_document(obj)
        try:
            if not len(doc) or type(obj.get('cursor')) is not int or obj['cursor']<1:
                raise ValueError('저장된 쪽 번호를 확인하세요.')
            with page_image(doc,min(len(doc),obj['cursor']),1450):
                pass
            if self.proj and self.file!=path:
                self.save()
        except Exception:
            doc.close()
            raise
        self.proj,self.file=obj,path
        self.load(doc)
        if obj.get('sourceType')=='jpg':
            self.status.set(f'JPG {len(self.doc)}쪽 확인 완료 · 2. 자동 분석을 누르세요.')

    def load(self,verified=None):
        incoming=verified if verified is not None else open_document(self.proj)
        if self.doc:
            self.doc.close()
        self.doc=incoming
        self.reviewer=''
        self.idx=None
        self.last_jpg_result = None
        self.mode.set('보기만')
        self.page_total.set(f'/ {len(self.doc)} 쪽')
        kind = 'JPG 폴더' if self.proj.get('sourceType') == 'jpg' else 'PDF'
        self.source_title.set(f"{kind}  ·  {self.proj['title']}  ·  {len(self.doc)}쪽")
        settings=self.proj.get('settings',{})
        defaults = dict(certificate='소방설비기사(전기)', year='', subject='', round='', number='1',
                        answer='', kind='unknown', source='', bookPage='', type='choice', count='4')
        for name, value in defaults.items():
            self.vars[name].set(value)
        for k,v in settings.get('meta',{}).items():
            if k in review.FIELDS:
                self.vars[k].set(v)
        self.cols.set(settings.get('cols',2));self.first.set(min(len(self.doc),self.proj['cursor']));self.last.set(settings.get('last',self.first.get()))
        self.goto(self.first.get());self.refresh();self.save()

    def save(self):
        if not self.proj:return
        self.file.parent.mkdir(parents=True,exist_ok=True)
        self.proj['settings']=dict(meta=self.meta(),cols=self.cols.get(),last=self.last.get())
        save_json(self.file,self.proj);self.status.set('저장 완료 · '+self.file.name)

    def commit_project(self, planned):
        previous = self.proj
        self.proj = planned
        try:
            self.save()
        except Exception:
            self.proj = previous
            raise
        self.refresh()
        if self.running:
            return
        if self.idx in self.visible:
            self.show_item(self.idx)
        else:
            self.idx = None
            self.paint()

    def goto(self,n):
        if not self.doc:return
        self.pg.set(max(1,min(len(self.doc),n)));self.img=page_image(self.doc,self.pg.get(),1450);self.paint()

    def paint(self):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.canvas.delete('all')
        if not self.doc or not hasattr(self,'img'):
            self.canvas.create_text(width/2, height/2, text='원본을 열면 여기에 표시됩니다.',
                                    fill='#52637a', font=('맑은 고딕', 12))
            return
        im=self.img.copy();im.thumbnail((max(1,width-16),max(1,height-16)))
        self.display=ImageTk.PhotoImage(im);self.w,self.h=im.size
        self.image_x, self.image_y = (width-self.w)//2, (height-self.h)//2
        self.canvas.create_image(self.image_x,self.image_y,image=self.display,anchor='nw')
        if self.idx is not None:
            q=self.proj['questions'][self.idx]
            for field,color in [('areas','#007b65'),('solutions','#ba5327')]:
                for p,(a,b,c,d) in q[field]:
                    if p==self.pg.get():self.canvas.create_rectangle(self.image_x+a*self.w,self.image_y+b*self.h,
                        self.image_x+c*self.w,self.image_y+d*self.h,outline=color,width=2)

    def down(self,e):
        self.start = None
        if (self.doc and not self.running and self.mode.get() != '보기만'
                and self.image_x <= e.x <= self.image_x+self.w and self.image_y <= e.y <= self.image_y+self.h):
            self.start=(e.x,e.y)
    def move(self,e):
        if not getattr(self,'start',None):return
        self.canvas.delete('rubber');self.canvas.create_rectangle(*self.start,e.x,e.y,outline='#1975b9',tags='rubber')
    def up(self,e):
        if self.doc and getattr(self,'start',None):
            self.guard(lambda:self.rectangle(e))
        self.start = None
        self.canvas.delete('rubber')
    def rectangle(self,e):
        x,y=self.start
        a,b=sorted([max(0,min(1,(v-self.image_x)/self.w)) for v in (x,e.x)])
        c,d=sorted([max(0,min(1,(v-self.image_y)/self.h)) for v in (y,e.y)])
        if b-a<.01 or d-c<.01:return
        area=[self.pg.get(),[a,c,b,d]];m=self.mode.get()
        if m=='새 문제':
            q=question(int(self.vars['number'].get()),area,self.meta())
            self.proj['questions'].append(q);self.idx=len(self.proj['questions'])-1
        else:
            q=self.selected();field='solutions' if m.startswith('해설') else 'areas'
            if '교체' in m:q[field]=[area]
            else:q[field].append(area)
            q['page']=q['areas'][0][0];q['text']=''
            require_review(q, ['영역 수정 · 경계와 정답 재검토'])
        self.save();self.refresh();self.paint()
        if m == '새 문제':
            self.show_item(self.idx)
    def selected(self):
        if self.idx is None:raise ValueError('목록에서 문항을 선택하세요.')
        return self.proj['questions'][self.idx]
    def refresh(self):
        self.list.delete(0,'end');self.visible=[]
        if not self.proj:
            self.refresh_actions()
            return
        for i,q in enumerate(self.proj['questions']):
            if self.only.get() and q['status']=='ready':continue
            self.visible.append(i)
            status = '사용 가능' if q['status']=='ready' else '검토 대기'
            sitting = f"{q['year']}년 {q['round']}회 · " if q.get('year') and q.get('round') else ''
            self.list.insert('end', f"{q['number']}번 · {sitting}{q['page']}쪽 · {status}")
            if self.idx==i:
                self.list.selection_set('end')
                self.list.see('end')
        self.refresh_actions()

    def refresh_actions(self):
        questions = self.proj['questions'] if self.proj else []
        ready = sum(q['status']=='ready' for q in questions)
        self.counts.set(f'전체 {len(questions)}  ·  검토 대기 {len(questions)-ready}  ·  사용 가능 {ready}'
                        if questions else '분석하면 이곳에 문항이 표시됩니다.')
        self.review_button.state(['!disabled' if questions else 'disabled'])
        self.analyze_button.state(['!disabled' if self.proj else 'disabled'])
        self.jpg_button.configure(style='TButton' if self.proj else 'Primary.TButton')
        can_export = self.proj and (ready if self.proj.get('sourceType')=='jpg' else questions)
        self.export_button.state(['!disabled' if can_export else 'disabled'])
        self.export_button.configure(style='Primary.TButton' if can_export else 'TButton')
        for button in self.review_buttons:
            button.state(['!disabled' if self.idx in self.visible else 'disabled'])
    def select(self,e=None):
        if self.running or not self.list.curselection():return
        self.idx=self.visible[self.list.curselection()[0]];q=self.selected()
        for k in ['certificate','year','round','subject','number','bookPage','type']:self.vars[k].set(q[k])
        self.vars['kind'].set(q['answer']['kind']);self.vars['answer'].set(','.join(map(str,q['answer']['ids'])));self.vars['source'].set(q['answer']['page'] or '');self.vars['count'].set(len(q['options']))
        self.mode.set('보기만')
        self.goto(q['page']);self.status.set(' · '.join(q['reasons']+checks(q)) or '문제·해설 영역을 확인하세요.')
        self.refresh_actions()
    def update(self,approve):
        original=self.selected();q=copy.deepcopy(original);v=lambda k:self.vars[k].get().strip()
        q.update(self.meta(),number=int(v('number')),bookPage=v('bookPage'),type=v('type'))
        q['options']=list(range(1,int(v('count'))+1)) if q['type']=='choice' else []
        q['answer']=dict(kind=v('kind'),ids=[int(i.strip()) for i in v('answer').split(',') if i.strip()],page=int(v('source')) if v('source') else None)
        issues=checks(q)
        key = review.item_key(q)
        if not key:
            issues.append(review.INVALID_KEY)
        if key and any(i!=self.idx and review.item_key(other)==key
                       for i,other in enumerate(self.proj['questions'])):
            issues.append('같은 회차·과목에 중복된 문항 번호가 있습니다.')
        if q['areas'] and any(i != self.idx and review.area_key(other) == review.area_key(q)
                              for i, other in enumerate(self.proj['questions'])):
            issues.append(review.SAME_AREA)
        if approve and issues:raise ValueError(' / '.join(issues))
        require_review(q, issues)
        if approve:
            q.update(reasons=[], status='ready')
            jpg=self.proj.get('sourceType')=='jpg'
            if not jpg:
                verify_project(self.proj)
            verify_crops(self.doc,q,jpg=jpg)
            reviewer=getattr(self,'reviewer','')
            if not reviewer:
                reviewer=sd.askstring('검수자 표시','원문과 정답을 확인한 검수자 별칭을 입력하세요. 개인 정보는 제외하세요.',parent=self.root)
                if reviewer is None:
                    return
                reviewer=reviewer.strip()
                if not reviewer:
                    raise ValueError('검수자 별칭이 필요합니다.')
                self.reviewer=reviewer
            q['manualReview']=dict(reviewer=reviewer,sourceCompared=True,automaticApproval=False,
                                   fingerprint=review_fingerprint(self.proj,q))
            q.setdefault('provenance',{}).update(boundaryVerified=True,answerVerified=True,
                choicesObserved=q['options'],sourceSha256=self.proj['pdfId'])
        if self.proj.get('profilePath'):
            from v2.pipeline import record_correction
            q['manualEdited']=True
            record_correction(Path(self.proj['profilePath']).parent,original,q)
        items = list(self.proj['questions'])
        items[self.idx] = q
        self.commit_project(dict(self.proj, questions=items))

    def auto_convert(self):
        if not self.proj:raise ValueError('먼저 PDF 또는 JPG 폴더를 선택하세요.')
        if self.proj.get('sourceType') == 'jpg':
            return self.auto_jpg()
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
                        self.status.set(f"{value['stage']} · {value['page']}/{value['totalPages']}쪽 · 추출 {value['questions']} · 사용 가능 {value['approved']} · 재처리 {value['reprocessing']} · 보류 {value['unresolved']} · 경과 {round(value['elapsedSeconds'])}초 · 남은 시간 {eta}"+((' · '+value['error']) if value['error'] else ''))
                    elif kind=='error':
                        self.running=False;mb.showerror('자동 변환 실패',value);return
                    else:
                        self.running=False;self.proj,self.file=value;self.load()
                        self.status.set(('중단 · 이어서 작업 후 자동 변환으로 재개' if self.cancel else '변환 종료 · 검증 통과 문항만 학습에 사용. 미확정 문항 및 회차별 ZIP: ')+str(self.file.parent))
                        return
            except queue.Empty:pass
            self.root.after(150,poll)
        poll()

    def auto_jpg(self):
        from v3.jpg_editor import study_workflow, available
        matches = available(self.proj)
        if not matches:
            self.first.set(1)
            self.last.set(len(self.doc))
            if mb.askyesno('일반 JPG 탐지', '이 폴더에 대응하는 저장된 회차 분석 자료가 없습니다. 일반 범위 탐지로 전체 JPG를 처리할까요?'):
                self.scan()
            return
        if len(matches) > 1:
            selection = self.choose_sitting(matches)
            if selection is None:
                return
        else:
            selection = matches[0]
        folder = self.file.parent/('jpg-candidates-'+uuid.uuid4().hex)
        snapshot = copy.deepcopy(self.proj)
        certificate = self.meta()['certificate']
        self.running = True
        self.cancel = False
        self.progress.configure(mode='indeterminate')
        self.progress.start()
        self.status.set('JPG 회차 확인 중 · 기존 검수와 일치하는 문항만 ZIP에 담습니다.')
        events = queue.Queue()

        def work():
            try:
                events.put((True, study_workflow(snapshot, selection, folder, certificate)))
            except Exception as exc:
                events.put((False, str(exc)))

        def poll():
            try:
                success, value = events.get_nowait()
            except queue.Empty:
                self.root.after(150, poll)
                return
            self.running = False
            self.progress.stop()
            self.progress.configure(mode='determinate')
            if not success:
                self.status.set('JPG 회차 분석 실패')
                mb.showerror('JPG 회차 분석 실패', value)
                return
            self.proj = review.merge_candidates(self.proj, value['candidates'])
            self.last_jpg_result = value['output']
            self.proj['lastJpgResult'] = str(self.last_jpg_result)
            self.save()
            self.refresh()
            report = value['report']
            released, held = len(report['released']), len(report['held'])
            outcome = f'학습용 ZIP {released}문항 저장' if released else '학습용 ZIP에 넣을 확인된 문항 없음'
            self.status.set(f'{outcome} · 보류 {held}문항 · 파일 → 최근 JPG 결과 폴더')

        threading.Thread(target=work, daemon=True).start()
        poll()

    def open_jpg_result(self):
        target = self.last_jpg_result or (self.proj or {}).get('lastJpgResult')
        if (not target or not Path(target).is_dir()
                or Path(target).resolve().parent != self.file.parent.resolve()
                or not (Path(target)/'review-summary.json').is_file()):
            raise ValueError('먼저 JPG 회차를 자동 분석하세요.')
        os.startfile(Path(target))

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
        from review_ui import compare_crops
        return compare_crops(self)

    def page_range(self):
        if not self.doc or not 1<=self.first.get()<=self.last.get()<=len(self.doc) or self.cols.get() not in (1,2):raise ValueError('페이지 범위 또는 단 설정 오류')
        return range(self.first.get(),self.last.get()+1)

    def export_layout(self):
        template = review.layout(self.selected())
        target = fd.asksaveasfilename(initialdir=self.file.parent, defaultextension='.json',
                                      filetypes=[('문항 영역 규칙', '*.json')])
        if target:
            if Path(target).suffix.lower() != '.json':
                raise ValueError('새 JSON 파일 이름을 입력하세요.')
            with Path(target).open('x', encoding='utf8') as stream:
                json.dump(template, stream, ensure_ascii=False, indent=2)
            self.status.set('영역 규칙 저장 · 정답과 검수 정보 제외')

    def import_layout(self):
        pages = self.page_range()
        source = fd.askopenfilename(filetypes=[('문항 영역 규칙', '*.json')])
        if not source:
            return
        template = review.checked_layout(json.loads(Path(source).read_text(encoding='utf-8-sig')))
        planned = review.apply_layout(self.proj, template, pages, self.meta(),
                                      int(self.vars['number'].get()), self.vars['type'].get())
        self.confirm_layout(planned)

    def repeat(self):
        q = self.selected()
        pages = self.page_range()
        start = int(q['number']) + pages.start - q['page']
        planned = review.apply_layout(self.proj, review.layout(q), pages, self.meta(), start, q['type'])
        self.confirm_layout(planned)

    def confirm_layout(self, planned):
        added = len(planned['questions']) - len(self.proj['questions'])
        if not added:
            self.status.set('동일한 영역이 이미 있어 추가하지 않았습니다.')
        elif mb.askyesno('영역 규칙 적용', f'{added}개를 검토 대기로 추가할까요? 정답은 복사하지 않습니다.'):
            self.commit_project(planned)
            self.status.set(f'검토 대기 {added}개 추가 · 문제 번호와 잘라낸 영역을 확인하세요.')

    def scan(self, fresh=False):
        pages = iter(self.page_range())
        meta, cols, kind = self.meta(), self.cols.get(), self.vars['type'].get()
        cache_dir = ROOT / 'private' / 'work' / 'detection-cache'
        self.running, self.cancel = True, False
        reused = 0
        pdf_data = None
        jpg_doc = self.doc if self.proj.get('sourceType') == 'jpg' else None
        def step():
            n=next(pages,None)
            if n is None or self.cancel:
                self.running=False;self.save();self.refresh()
                self.status.set(('탐지 중단' if self.cancel else '탐지 완료') + f' · 캐시 재사용 {reused}쪽')
                return
            self.status.set(f'{n} / {self.last.get()}쪽 탐지 중');result=[]
            def work():
                try:
                    nonlocal pdf_data
                    if jpg_doc is not None:
                        # The immutable page index has already been validated when opening.
                        # Each image is still checked against its expected digest on access.
                        source=jpg_doc
                    else:
                        from bank import pdfium
                        if pdf_data is None:
                            pdf_data=verified_pdf(self.proj)
                        source=pdfium.PdfDocument(pdf_data)
                    with source as doc:
                        result.append(review.scan_page(self.proj, doc, n, cols, meta, kind, cache_dir, fresh=fresh))
                except Exception as err:result.append(err)
            thread=threading.Thread(target=work,daemon=True);thread.start()
            def poll():
                if thread.is_alive():self.root.after(120,poll);return
                if isinstance(result[0],Exception):
                    self.running=False;mb.showerror('탐지 실패',str(result[0]));return
                nonlocal reused
                candidates, cached = result[0]
                reused += int(cached)
                try:
                    planned = review.merge_candidates(self.proj, candidates, n)
                    self.first.set(min(n + 1, self.last.get()))
                    self.commit_project(planned)
                except Exception as exc:
                    self.running = False
                    mb.showerror('쪽 저장 실패', str(exc))
                    return
                self.root.after(1, step)
            poll()
        step()

    def unrecognized(self):
        pages=self.proj.get('unrecognizedPages',[])
        if not pages:
            mb.showinfo('미탐지 페이지','기록된 미탐지 페이지가 없습니다.');return
        n=sd.askinteger('미탐지 페이지','탐지되지 않은 쪽: '+', '.join(map(str,sorted(set(pages))[:80]))+'\n확인할 PDF 페이지',initialvalue=pages[0],minvalue=1,maxvalue=len(self.doc))
        if n:self.goto(n)

    def answers(self):
        self.ensure_saved_fields()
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
            answer = dict(kind=r['kind'].strip(), ids=[int(i) for i in r['ids'].split('|') if i.strip()],
                          page=int(r['page']))
            if (answer['kind'] not in ('single', 'multiple', 'none', 'all', 'self')
                    or any('정답 번호' in reason or '유형과 정답' in reason
                           for reason in checks(dict(hits[0], answer=answer)))):
                raise ValueError(f"{r['number']}번 정답 번호와 정답 방식을 확인하세요.")
            changes.append((hits[0], answer))
        edits = {id(q): a for q, a in changes if q['answer'] != a}
        items = list(self.proj['questions'])
        for i, item in enumerate(items):
            if id(item) in edits:
                q = copy.deepcopy(item)
                q['answer'] = edits[id(item)]
                require_review(q, ['정답표 원문 대조 필요'])
                items[i] = q
        self.commit_project(dict(self.proj, questions=items))
        self.status.set(f'정답표 변경 {len(edits)}개 · 검토 대기')
    def output(self):
        if not self.proj:return
        self.ensure_saved_fields()
        report = review.assess(self.proj)
        invalid = [row for row in report['rows']
                   if not row['eligible'] and self.proj['questions'][row['index']]['status'] == 'ready']
        if invalid:
            raise ValueError('기존 사용 가능 문항에 검토가 필요합니다. 검토 목록에서 사유를 확인하세요.')
        path=fd.asksaveasfilename(initialdir=ROOT/'private/work',defaultextension='.zip',filetypes=[('문제은행','*.zip')])
        if path:
            self.proj['version']+=1
            try:result=export(self.proj,path)
            except Exception:
                self.proj['version']-=1;raise
            self.save();self.status.set('ZIP 저장 · 사용 가능 '+str(sum(q['status']=='ready' for q in result['questions']))+'문항')

if __name__=='__main__':
    root=tk.Tk();Editor(root);root.mainloop()
