"""Open a copy of an existing project using the real Tk converter widgets."""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from converter import Editor,tk
from bank import ROOT

root=tk.Tk();root.withdraw()
try:
    editor=Editor(root)
    editor.proj=json.loads((ROOT/'private/work/choice.json').read_text(encoding='utf8'))
    editor.file=ROOT/'private/v2/ui-smoke-project.json'
    editor.load();root.update();editor.idx=0;editor.refresh();editor.paint();root.update()
    assert editor.list.size()==4
    editor.proj['profilePath']=str(ROOT/'private/v2'/editor.proj['pdfId'][:16]/'profile.json')
    editor.profile_view();root.update()
    print('PASS Tk widgets, existing project load, original page render, source coordinates, profile editor')
finally:
    if 'editor' in locals() and editor.doc:editor.doc.close()
    root.destroy()
