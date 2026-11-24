"""Full existing-book conversion with durable progress; no source modification."""
from pathlib import Path
import json
from bank import ROOT
from .pipeline import Job

def main():
    for pdf in sorted((ROOT/'private/input').glob('*.pdf'),key=lambda f:('실기' in f.name,f.name)):
        def progress(obj):
            if obj['page']%50==0 or obj['page']==obj['totalPages']:
                print(pdf.name,obj['stage'],obj['page'],obj['totalPages'],obj['questions'],obj['approved'],flush=True)
        Job(pdf,progress=progress).run(retry=False)

if __name__=='__main__':main()
