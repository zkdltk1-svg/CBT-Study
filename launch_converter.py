"""일반 Python 설치를 우선하고, 동봉된 PDFium이 있으면 오프라인 재사용."""
from pathlib import Path
import importlib.util
import shutil
import sys
if not importlib.util.find_spec('pypdfium2'):
    binary=shutil.which('pdftoppm')
    if binary:
        candidates=[parent/'python/Lib/site-packages' for parent in Path(binary).parents]
        for folder in candidates:
            if (folder/'pypdfium2/__init__.py').is_file():
                sys.path.append(str(folder))
                break
from converter import Editor, tk
if __name__=='__main__':
    root=tk.Tk()
    Editor(root)
    root.mainloop()
