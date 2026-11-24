"""Refresh the existing source distribution without private books or bank data."""
import os
import tempfile
import zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def main():
    files=[]
    for pattern in ('*.py','*.ps1','*.cmd','*.md','requirements*.txt','TRANSFER-GUIDE.txt'):
        files+=list(ROOT.glob(pattern))
    files+=list((ROOT/'app').glob('*'))+list((ROOT/'v2').glob('*.py'))
    files+=list((ROOT/'tests').glob('*.py'))+list((ROOT/'tests').glob('*.mjs'))
    files=[f for f in sorted(set(files)) if f.is_file()]
    with tempfile.NamedTemporaryFile(dir=ROOT,suffix='.tmp',delete=False) as stream:temp=stream.name
    try:
        with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED) as archive:
            for file in files:archive.write(file,file.relative_to(ROOT).as_posix())
        with zipfile.ZipFile(temp) as archive:
            assert all(not n.startswith('private/') and not n.lower().endswith('.pdf') for n in archive.namelist())
            assert archive.testzip() is None
        os.replace(temp,ROOT/'CBT-Study.zip')
    finally:
        if os.path.exists(temp):os.unlink(temp)
    print('Packaged existing CBT-Study.zip:',len(files),'files; no private data')

if __name__=='__main__':main()
