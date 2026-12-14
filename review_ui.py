"""Modal batch review for the existing Tk converter. Approval stays in the single-item editor."""
from datetime import datetime
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog as fd, messagebox as mb, ttk

from publish_reviewed import SCOPES, publish, save_report
from review_workflow import assess, with_metadata, FIELDS

STATES = ('검토 대기', '발행 가능', '전체')
ALL = '사유 전체'


class ReviewWindow:
    def __init__(self, editor):
        self.editor = editor
        self.win = win = tk.Toplevel(editor.root)
        win.title('문항 검토 및 발행')
        win.geometry('990x640')
        win.minsize(790, 510)
        win.transient(editor.root)
        win.protocol('WM_DELETE_WINDOW', self.close)
        win.bind('<Escape>', lambda _: self.close())
        self.busy = False
        self.report = assess(editor.proj)
        self.state = tk.StringVar(win, STATES[0] if self.report['held'] else STATES[1])
        self.issue = tk.StringVar(win, ALL)
        self.search = tk.StringVar(win)
        self.summary = tk.StringVar(win)
        self.detail = tk.StringVar(win)
        self.status = tk.StringVar(win)
        body = ttk.Frame(win, padding=(18, 16))
        body.pack(fill='both', expand=True)
        ttk.Label(body, text='검토 목록', style='Title.TLabel').pack(anchor='w')
        ttk.Label(body, textvariable=self.summary).pack(anchor='w', pady=(2, 10))
        filters = ttk.Frame(body)
        filters.pack(fill='x', pady=(0, 10))
        ttk.Combobox(filters, textvariable=self.state, values=STATES, state='readonly',
                     width=11).pack(side='left')
        self.reasons = ttk.Combobox(filters, textvariable=self.issue, state='readonly', width=27)
        self.reasons.pack(side='left', padx=6)
        ttk.Label(filters, text='검색').pack(side='left', padx=(4, 6))
        ttk.Entry(filters, textvariable=self.search, width=19).pack(side='left', fill='x', expand=True)
        ttk.Button(filters, text='표시 항목 선택', command=self.select_all).pack(side='right', padx=(6, 0))

        box = ttk.Frame(body)
        box.pack(fill='both', expand=True)
        headings = [('state', '상태', 86), ('page', '쪽', 46), ('number', '번호', 50),
                    ('year', '연도', 56), ('round', '회차', 78), ('subject', '과목', 116),
                    ('certificate', '자격증', 112), ('issue', '첫 번째 사유', 215)]
        self.tree = tree = ttk.Treeview(box, show='headings', selectmode='extended',
                                        columns=[key for key, *_ in headings])
        for key, name, width in headings:
            tree.heading(key, text=name)
            tree.column(key, width=width, minwidth=min(50, width), anchor='w' if width > 100 else 'center')
        tree.tag_configure('held', foreground='#914711')
        tree.tag_configure('ready', foreground='#096657')
        scrollbar = ttk.Scrollbar(box, command=tree.yview)
        tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right', fill='y')
        tree.pack(fill='both', expand=True)
        tree.bind('<<TreeviewSelect>>', self.details)
        tree.bind('<Double-Button-1>', lambda e: self.open_row() if tree.identify_row(e.y) else None)
        tree.bind('<Return>', lambda _: self.open_row())
        tree.bind('<Control-a>', lambda _: self.select_all())
        ttk.Label(body, textvariable=self.detail, style='Muted.TLabel', wraplength=740,
                  justify='left').pack(fill='x', pady=(7, 3))
        ttk.Label(body, textvariable=self.status).pack(anchor='w')
        self.progress = ttk.Progressbar(body, mode='determinate')
        self.progress.pack(fill='x', pady=(6, 12))
        actions = ttk.Frame(body)
        actions.pack(fill='x')
        self.buttons = []
        for title, fn in [('문항 열기', self.open_row), ('선택 정보 수정', self.edit),
                          ('품질 보고서', self.report_file), ('검수본 발행…', self.edition)]:
            button = ttk.Button(actions, text=title, command=fn,
                                style='Primary.TButton' if fn == self.edition else 'TButton')
            self.buttons.append(button)
            button.pack(side='left', padx=(0, 5))
        self.exit = ttk.Button(actions, text='닫기', command=self.close)
        self.exit.pack(side='right')
        for var in (self.state, self.issue, self.search):
            var.trace_add('write', self.refresh)
        self.refresh()
        win.grab_set()

    def close(self):
        if self.busy:
            self.cancel.set()
            self.status.set('현재 검사 단계가 끝나면 발행을 중단합니다.')
            return
        self.win.destroy()

    def refresh(self, *_):
        data = self.report
        self.summary.set(f"전체 {data['total']}  ·  검토 대기 {data['held']}  ·  발행 가능 {data['eligible']}"
                         f"  ·  번호 공백 {len(data['numberGaps'])}구간  ·  미탐지 {len(data['unrecognizedPages'])}쪽")
        self.reasons.configure(values=[ALL, *data['issues']])
        self.tree.delete(*self.tree.get_children())
        terms = self.search.get().casefold().split()
        for row in data['rows']:
            label = STATES[int(row['eligible'])]
            if self.state.get() not in (label, STATES[2]):
                continue
            if self.issue.get() != ALL and self.issue.get() not in row['issues']:
                continue
            info = [row[k] or '—' for k in ('page', 'number', 'year', 'round', 'subject', 'certificate')]
            if not all(t in ' '.join(map(str, info + row['issues'])).casefold() for t in terms):
                continue
            self.tree.insert('', 'end', iid=str(row['index']),
                             values=[label, *info, next(iter(row['issues']), '—')],
                             tags=('ready' if row['eligible'] else 'held',))
        self.details()

    def select_all(self):
        self.tree.selection_set(self.tree.get_children())
        return 'break'

    def selected(self):
        return [int(i) for i in self.tree.selection()]

    def details(self, *_):
        ids = self.selected()
        text = '연도·회차·과목·번호로 검색하세요. 두 번 누르면 원본과 대조할 수 있습니다.'
        if len(ids) == 1:
            row = self.report['rows'][ids[0]]
            text = ' / '.join(row['issues']) or '검수 정보가 일치합니다. 발행 시 원본 파일과 잘라낸 이미지를 다시 확인합니다.'
        elif len(ids) > 1:
            text = '선택한 문항 중 발행 가능 ' + str(sum(self.report['rows'][i]['eligible'] for i in ids)) + '개'
        self.detail.set(text[:160])
        if not self.busy:
            self.status.set(f'표시 {len(self.tree.get_children())}개  ·  선택 {len(ids)}개')
            for button, ok in zip(self.buttons, (len(ids) == 1, bool(ids), True, self.report['eligible'])):
                button.state(['!disabled' if ok else 'disabled'])

    def open_row(self):
        ids = self.selected()
        if self.busy or len(ids) != 1:
            return
        self.close()
        self.editor.guard(lambda: self.editor.show_item(ids[0]))

    def dialog(self, title):
        dialog = tk.Toplevel(self.win)
        dialog.transient(self.win)
        dialog.title(title)
        dialog.resizable(False, False)
        dialog.grab_set()
        dialog.bind('<Destroy>', lambda event: self.win.grab_set() if event.widget == dialog else None)
        dialog.bind('<Escape>', lambda _: dialog.destroy())
        frame = ttk.Frame(dialog, padding=18)
        frame.pack(fill='both', expand=True)
        return dialog, frame

    def edit(self):
        ids = self.selected()
        if not ids or self.busy:
            return
        dialog, frame = self.dialog('선택 정보 수정')
        ttk.Label(frame, text=f'{len(ids)}개 문항 · 빈 칸은 그대로 둡니다.').pack(anchor='w')
        ttk.Label(frame, text='변경한 문항은 다시 원문 대조가 필요합니다.',
                  style='Muted.TLabel').pack(anchor='w', pady=(3, 10))
        values = {}
        for key, label in zip(FIELDS, ('자격증', '연도', '회차', '과목')):
            row = ttk.Frame(frame)
            row.pack(fill='x', pady=3)
            ttk.Label(row, text=label, width=9).pack(side='left')
            values[key] = tk.StringVar(dialog)
            ttk.Entry(row, textvariable=values[key], width=31).pack(side='right')

        def apply():
            try:
                fields = {k: v.get().strip() for k, v in values.items() if v.get().strip()}
                planned, changed = with_metadata(self.editor.proj, ids, fields)
                if changed and not mb.askyesno('검토 대기로 변경', f'{len(changed)}개 문항의 시험 정보를 수정할까요?',
                                               parent=dialog):
                    return
                if changed:
                    self.editor.commit_project(planned)
                dialog.destroy()
                self.report = assess(self.editor.proj)
                self.issue.set(ALL)
                self.state.set(STATES[0])
                self.search.set('')
                self.tree.selection_set([str(i) for i in changed])
                if changed:
                    self.tree.see(str(changed[0]))
            except Exception as exc:
                mb.showerror('수정 실패', str(exc), parent=self.win)
        ttk.Button(frame, text='수정 내용 확인', command=apply,
                   style='Primary.TButton').pack(fill='x', pady=(12, 0))

    def report_file(self):
        path = fd.asksaveasfilename(parent=self.win, initialdir=self.editor.file.parent, initialfile='review.json',
                                    defaultextension='.json', filetypes=[('검토 보고서', '*.json')])
        if path:
            try:
                save_report(self.editor.proj, path)
                self.status.set('품질 보고서 저장 · ' + Path(path).name)
            except Exception as exc:
                mb.showerror('저장 실패', str(exc), parent=self.win)

    def edition(self):
        dialog, frame = self.dialog('검수본 발행')
        options = {}
        selected = self.selected()
        shown = [int(i) for i in self.tree.get_children()]
        for name, indices in [('선택한 문항', selected), ('현재 목록', shown),
                              ('작업 전체', list(range(self.report['total'])))]:
            count = sum(self.report['rows'][i]['eligible'] for i in indices)
            if count:
                options[f'{name} · 발행 {count}개 / 보류 {len(indices)-count}개'] = indices
        choice = tk.StringVar(dialog, next(iter(options)))
        ttk.Label(frame, text='발행 범위').pack(anchor='w')
        ttk.Combobox(frame, textvariable=choice, values=list(options), state='readonly',
                     width=39).pack(fill='x', pady=(4, 8))
        flags = {}
        for scope, (_, label) in SCOPES.items():
            flags[scope] = tk.BooleanVar(dialog, scope == 'sitting')
            ttk.Checkbutton(frame, text=label, variable=flags[scope]).pack(anchor='w')
        ttk.Label(frame, text='원문 대조가 확인된 문항만 저장합니다.\n전권 묶음도 모든 쪽의 검수 완료를 뜻하지 않습니다.',
                  style='Muted.TLabel').pack(anchor='w', pady=(6, 12))

        def start():
            scopes = [scope for scope, v in flags.items() if v.get()]
            if not scopes:
                mb.showinfo('발행 단위', '발행 단위를 선택하세요.', parent=dialog)
                return
            parent = fd.askdirectory(parent=dialog, initialdir=self.editor.file.parent,
                                     title='결과 폴더를 만들 위치 선택', mustexist=True)
            if parent:
                target = Path(parent) / datetime.now().strftime('CBT-%Y%m%d-%H%M%S')
                indices = options[choice.get()]
                dialog.destroy()
                self.start_publish(target, scopes, indices)
        ttk.Button(frame, text='저장 위치 선택', command=start, style='Primary.TButton').pack(fill='x')

    def start_publish(self, target, scopes, indices):
        if self.busy:
            return
        self.busy = self.editor.running = True
        self.editor.cancel = False
        self.cancel = threading.Event()
        for button in self.buttons:
            button.state(['disabled'])
        self.exit.configure(text='발행 중단')
        events = queue.Queue()
        project = self.editor.proj

        def progress(stage, n, total):
            if self.cancel.is_set() or self.editor.cancel:
                raise InterruptedError('발행을 중단했습니다.')
            events.put(('progress', (stage, n, total)))

        def worker():
            try:
                result = publish(project, target, scopes, indices=indices, progress=progress)
                events.put(('done', result))
            except Exception as exc:
                events.put(('error', str(exc)))

        def poll():
            try:
                while True:
                    event, data = events.get_nowait()
                    if event == 'progress':
                        stage, n, total = data
                        self.status.set(f'{stage} · {n}/{total}')
                        self.progress.configure(maximum=total, value=n)
                        continue
                    self.busy = self.editor.running = False
                    self.exit.configure(text='닫기')
                    self.details()
                    if event == 'done':
                        message = f"발행 {data['released']}문항 · 보류 {data['held']}문항 · ZIP {len(data['files'])}개"
                        self.status.set(message)
                        mb.showinfo('발행 완료', message + '\n' + str(target), parent=self.win)
                    else:
                        self.status.set('발행 중단 · 기존 작업 유지')
                        mb.showerror('발행 중단', data, parent=self.win)
                    return
            except queue.Empty:
                self.win.after(70, poll)
        threading.Thread(target=worker, daemon=True).start()
        poll()

def compare_crops(editor):
    """Show each source page and its actual crop together, including continuations."""
    from PIL import ImageDraw, ImageTk
    from bank import page_image, crop_image

    item = editor.selected()
    win = tk.Toplevel(editor.root)
    win.title(f"{item['number']}번 · 원문과 추출 영역 대조")
    win.geometry('1010x700')
    win.minsize(710, 440)
    win.transient(editor.root)
    win.bind('<Escape>', lambda _: win.destroy())
    heading = ttk.Frame(win, padding=(16, 12))
    heading.pack(fill='x')
    ttk.Label(heading, text='원문 위치   /   잘라낸 이미지', style='Title.TLabel').pack(side='left')
    ttk.Button(heading, text='닫기', command=win.destroy).pack(side='right')
    scale = tk.StringVar(win, '화면 맞춤')
    size = ttk.Combobox(heading, textvariable=scale, state='readonly', width=13,
                        values=['화면 맞춤', '원본 크기'])
    size.pack(side='right', padx=8)
    pane = ttk.Frame(win)
    pane.pack(fill='both', expand=True)
    pane.rowconfigure(0, weight=1)
    pane.columnconfigure(0, weight=1)
    canvas = tk.Canvas(pane, background='#e8edf2', highlightthickness=0)
    canvas.grid(row=0, column=0, sticky='nsew')
    horizontal = ttk.Scrollbar(pane, orient='horizontal', command=canvas.xview)
    vertical = ttk.Scrollbar(pane, orient='vertical', command=canvas.yview)
    horizontal.grid(row=1, column=0, sticky='ew')
    vertical.grid(row=0, column=1, sticky='ns')
    canvas.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
    win.bind('<MouseWheel>', lambda e: canvas.yview_scroll(-int(e.delta / 120), 'units'))
    win.bind('<Shift-MouseWheel>', lambda e: canvas.xview_scroll(-int(e.delta / 120), 'units'))
    win.images = []
    jpg = editor.proj.get('sourceType') == 'jpg'

    def attach(image, x, y):
        photo = ImageTk.PhotoImage(image, master=win)
        win.images.append(photo)
        canvas.create_image(x, y, anchor='nw', image=photo)

    def paint(*_):
        canvas.delete('all')
        win.images.clear()
        width = max(670, canvas.winfo_width())
        side = min(255, width // 3)
        y = 12
        try:
            for field, label, color in [('areas', '문제', '#087767'), ('solutions', '해설', '#a64911')]:
                regions = item[field]
                if not regions:
                    canvas.create_text(18, y, anchor='nw', fill=color, text=label + ' 영역 없음')
                    y += 36
                for i, (page, rect) in enumerate(regions, 1):
                    with page_image(editor.doc, page, None if jpg else 1700) as source:
                        with crop_image(source, rect) as cut:
                            text = f'{label} {i} / {len(regions)}   ·   {page}쪽   ·   {cut.width} × {cut.height} px'
                            canvas.create_text(18, y, anchor='nw', text=text, fill=color,
                                               font=('맑은 고딕', 11, 'bold'))
                            y += 32
                            if scale.get() == '화면 맞춤':
                                cut.thumbnail((width - side - 52, 3000))
                            source.thumbnail((side, 390))
                            bounds = tuple(round(v * n) for v, n in zip(rect, source.size * 2))
                            ImageDraw.Draw(source).rectangle(bounds, outline=color, width=3)
                            attach(source, 16, y)
                            attach(cut, side + 34, y)
                            y += max(source.height, cut.height) + 24
        except Exception as exc:
            win.destroy()
            mb.showerror('원문 대조 실패', str(exc), parent=editor.root)
            return
        canvas.configure(scrollregion=(0, 0, max(width, canvas.bbox('all')[2] + 18), y))
        canvas.xview_moveto(0)
        canvas.yview_moveto(0)

    win.update_idletasks()
    win.grab_set()
    size.bind('<<ComboboxSelected>>', paint)
    paint()
    return win
