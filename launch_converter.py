"""일반 Python 설치를 우선하고, 동봉된 PDFium이 있으면 오프라인 재사용."""
from pathlib import Path
import importlib.util
import shutil
import sys
import traceback
if __name__ == '__main__' and sys.argv[1:2] == ['--v3-batch']:
    # Route the same public batch pipeline; no per-question coordinates or GUI
    # state are involved. Keep the legacy editor's normal launch unchanged.
    del sys.argv[1]
    from v3.book_pipeline import main
    main()
    raise SystemExit(0)
if not importlib.util.find_spec('pypdfium2'):
    binary=shutil.which('pdftoppm')
    if binary:
        candidates=[parent/'python/Lib/site-packages' for parent in Path(binary).parents]
        for folder in candidates:
            if (folder/'pypdfium2/__init__.py').is_file():
                sys.path.append(str(folder))
                break
def launch_window():
    from converter import Editor, tk
    root = tk.Tk()
    Editor(root)
    root.mainloop()


def launch_windowed():
    # pythonw has no standard streams. Keep progress and startup tracebacks on disk.
    log = Path(__file__).resolve().parent/'private/work/converter-launch.log'
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open('a', encoding='utf8', buffering=1) as stream:
            old_streams = sys.stdout, sys.stderr
            sys.stdout = sys.stderr = stream
            try:
                launch_window()
            except Exception:
                traceback.print_exc()
                raise
            finally:
                sys.stdout, sys.stderr = old_streams
    except Exception as error:
        import tkinter as tk
        from tkinter import messagebox
        root = tk._default_root or tk.Tk()
        root.withdraw()
        messagebox.showerror('변환기 시작 실패', f'{error}\n\n기록: {log}', parent=root)
        root.destroy()
        return 1
    return 0


if __name__=='__main__':
    if sys.argv[1:2] == ['--windowed'] or sys.stdout is None:
        raise SystemExit(launch_windowed())
    launch_window()
