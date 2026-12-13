"""Interactive local snapshot manager. Does not access browser profiles."""
from datetime import datetime
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from snapshot import load_manifest, summary


class Recovery:
    def __init__(self, window):
        self.root = window
        self.bin = Path(__file__).resolve().with_name('snapshot.py')
        self.project = self.bin.parents[1]
        self.portable = (self.bin.parent / 'snapshots').is_dir()
        self.busy = False
        self.events = queue.Queue()
        window.title('CBT Study · 백업과 복구')
        window.geometry('820x600')
        window.minsize(670, 500)
        window.protocol('WM_DELETE_WINDOW', self.close)
        window.option_add('*Font', ('맑은 고딕', 10))
        body = ttk.Frame(window, padding=22)
        body.pack(fill='both', expand=True)
        ttk.Label(body, text='프로그램과 교재 백업', font=('맑은 고딕', 16, 'bold')).pack(anchor='w')
        ttk.Label(body, text='작업 중에는 변환기와 파일 편집기를 닫아 두세요. 학습 기록은 CBT 앱의 전체 백업으로 따로 보관합니다.',
                  wraplength=610).pack(anchor='w', pady=(5, 14))
        self.vault = tk.StringVar(value=str(self.bin.parent if self.portable else
                                           self.project / 'private/recovery/vault'))
        row = ttk.Frame(body)
        row.pack(fill='x')
        ttk.Entry(row, textvariable=self.vault, state='readonly').pack(side='left', fill='x', expand=True)
        self.actions = [ttk.Button(row, text='보관소 선택', command=self.choose)]
        self.actions[-1].pack(side='left', padx=(6, 0))
        self.caption = tk.StringVar()
        ttk.Label(body, textvariable=self.caption).pack(anchor='w', pady=8)
        self.table = ttk.Treeview(body, columns=('name', 'date', 'count', 'size'), show='headings',
                                  height=5, selectmode='browse')
        for key, title, width in [('name', '백업 이름', 210), ('date', '생성 시각', 160),
                                   ('count', '파일 수', 95), ('size', '원래 크기', 115)]:
            self.table.heading(key, text=title)
            self.table.column(key, width=width)
        self.table.pack(fill='both', expand=True)
        bar = ttk.Frame(body)
        bar.pack(fill='x', pady=12)
        for action, title in [('create', '새 백업 만들기'), ('verify', '선택 백업 검증'),
                              ('study', '앱과 문제은행 복원'), ('restore', '전체 복원')]:
            if action == 'create' and self.portable:
                continue
            button = ttk.Button(bar, text=title, command=lambda a=action: self.start(a))
            self.actions.append(button)
            button.pack(side='left', padx=(0, 8))
        self.progress = ttk.Progressbar(body, mode='indeterminate')
        self.progress.pack(fill='x')
        self.log = tk.Text(body, height=6, state='disabled', wrap='word', font=('맑은 고딕', 9))
        self.log.pack(fill='both', pady=(10, 0))
        self.load()

    def close(self):
        if self.busy:
            messagebox.showinfo('작업 중', '안전한 종료를 위해 작업이 끝날 때까지 기다려 주세요.')
        else:
            self.root.destroy()

    def tell(self, line):
        self.log.configure(state='normal')
        self.log.insert('end', line + '\n')
        self.log.see('end')
        self.log.configure(state='disabled')

    def choose(self):
        path = filedialog.askdirectory(title='packs와 snapshots를 담을 전용 폴더를 선택하세요.')
        if path:
            self.vault.set(path)
            self.load()

    def load(self):
        self.table.delete(*self.table.get_children())
        vault = Path(self.vault.get())
        ref = next(p for p in [vault, *vault.parents] if p.exists())
        self.caption.set(f'사용 가능한 공간 {shutil.disk_usage(ref).free / 2**30:.1f} GiB · 복원은 새 폴더에만 가능합니다.')
        entries = []
        for file in (vault / 'snapshots').glob('*.sha256'):
            try:
                data = load_manifest(vault, file.stem)
                info = summary(data)
                entries.append((data['utc'], info))
            except Exception as exc:
                self.tell(f'읽기 실패 · {file.stem} · {exc}')
        for timestamp, item in sorted(entries, key=lambda e: e[0], reverse=True):
            date = datetime.fromisoformat(timestamp).astimezone().strftime('%Y-%m-%d %H:%M')
            self.table.insert('', 'end', iid=item['snapshot'], values=(
                item['snapshot'], date, f"{item['files']:,}", f"{item['bytes'] / 2**30:.2f} GiB"))
        rows = self.table.get_children()
        if rows:
            self.table.selection_set(rows[0])

    def start(self, action):
        if self.busy:
            return
        args = [sys.executable, '-B', '-u', '-X', 'utf8', str(self.bin),
                'restore' if action == 'study' else action, '--vault', self.vault.get()]
        selected = self.table.selection()
        if action == 'create':
            if not messagebox.askokcancel('백업 만들기', '원본 교재가 포함된 로컬 백업입니다. 공개 폴더에 저장하지 마세요.\n'
                                          '기존 백업과 같은 내용은 재사용합니다. 계속할까요?'):
                return
            args += ['--root', str(self.project)]
            if selected:
                args += ['--base', selected[0]]
        elif not selected:
            messagebox.showinfo('백업 선택', '먼저 백업을 선택하세요.')
            return
        else:
            args += ['--name', selected[0]]
            if action in ('restore', 'study'):
                dest = filedialog.askdirectory(title='복원할 새 폴더의 상위 폴더 선택')
                if not dest:
                    return
                folder = Path(dest) / ('CBT-restore-' + datetime.now().strftime('%Y%m%d-%H%M%S'))
                args += ['--out', str(folder)]
                if action == 'study':
                    for rel in ('app', 'Start-CBT.cmd', 'serve.py', 'private/delivery'):
                        args += ['--only', rel]
                self.tell(f'복원 위치 · {folder}')
        self.busy = True
        for button in self.actions:
            button.configure(state='disabled')
        self.progress.start()
        self.tell('파일 상태와 내용을 확인하고 있습니다.')

        def work():
            try:
                with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      text=True, encoding='utf8', errors='replace',
                                      creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as proc:
                    for line in proc.stdout:
                        self.events.put(line.rstrip())
                    self.events.put(proc.wait())
            except OSError as exc:
                self.events.put(str(exc))
                self.events.put(1)
        threading.Thread(target=work).start()
        self.root.after(150, self.poll)

    def poll(self):
        while not self.events.empty():
            msg = self.events.get_nowait()
            if isinstance(msg, int):
                self.progress.stop()
                self.busy = False
                for button in self.actions:
                    button.configure(state='normal')
                self.tell('검증 완료' if not msg else '작업 실패 · 위의 오류와 남은 공간을 확인하세요.')
                self.load()
                return
            self.tell(msg)
        self.root.after(150, self.poll)


if __name__ == '__main__':
    root = tk.Tk()
    Recovery(root)
    root.mainloop()
