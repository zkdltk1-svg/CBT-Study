"""Export a compatibility test ZIP from the existing source-reviewed V2 corpus.

This is not an automatically approved V3 bank. A distinct bank ID prevents
updates to an existing user's bank or its learning records.
"""
import argparse
import json
import uuid
from pathlib import Path
from bank import export


def build(reference,output):
    if output.exists(): raise ValueError('output already exists')
    project=json.loads(reference.read_text(encoding='utf8'))
    if not project.get('questions'): raise ValueError('no reviewed questions')
    for q in project['questions']:
        p=q.get('provenance',{})
        if not (q.get('status')=='ready' and p.get('engine')=='codex-visual-source-review'
                and p.get('boundaryVerified') and p.get('answerVerified') and p.get('trainingSample')):
            raise ValueError('only existing visually source-reviewed training examples allowed')
    project['id']=str(uuid.uuid5(uuid.NAMESPACE_URL,'cbt-v3-compatibility-source-reviewed-training'))
    project['title']='V3 호환성 시험 · 원본 대조 개발 표본'
    project['version']=1
    for q in project['questions']:
        q['id']=str(uuid.uuid5(uuid.UUID(project['id']),str(q['number'])))
    return export(project,output)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('reference',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args();result=build(a.reference,a.output)
    print(f"compatibility sample: {len(result['questions'])} visually reviewed training items")


if __name__=='__main__': main()
