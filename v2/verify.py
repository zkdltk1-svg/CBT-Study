"""Reproducible local checks with exit codes and preserved logs."""
import json
import os
import subprocess
import sys
from bank import ROOT,save_json,fingerprint

def main():
    commands=[('unit',[sys.executable,'-m','unittest','discover','-s','tests','-p','test_v2.py','-v']),
        ('app-logic',['node','tests/flows.mjs']),('tk',[sys.executable,'tests/ui_smoke.py']),
        ('compile',[sys.executable,'-m','compileall','-q','bank.py','converter.py','launch_converter.py','v2']),
        ('js-app',['node','--check','app/app.js']),('js-archive',['node','--check','app/archive.js']),
        ('artifacts',[sys.executable,'-m','v2.check_artifacts'])]
    logs=ROOT/'private/v2/test-logs';logs.mkdir(exist_ok=True)
    results=[]
    for name,cmd in commands:
        proc=subprocess.run(cmd,cwd=ROOT,capture_output=True,timeout=300,env=dict(os.environ,PYTHONIOENCODING='utf-8'))
        (logs/(name+'.txt')).write_bytes(proc.stdout+proc.stderr)
        results.append(dict(name=name,exitCode=proc.returncode,command=cmd));print(name,proc.returncode,flush=True)
    backup=sorted((ROOT/'private/backups').glob('pre-v2-*'))[0]
    manifest=json.loads((backup/'manifest.json').read_text(encoding='utf-8-sig'))
    preservation=[]
    for row in manifest:
        path=__import__('pathlib').Path(row['path']);prefix=path.parts[0]
        target=(ROOT/'private'/path) if prefix in ['input','work'] else ROOT/path
        if prefix=='app' or prefix=='input' or (prefix=='work' and target.suffix in ['.json','.zip']):
            preservation.append(dict(path=str(target),unchanged=target.exists() and fingerprint(target).lower()==row['sha256'].lower()))
    save_json(ROOT/'private/v2/test-results.json',dict(checks=results,preservation=preservation,
        browser='browser-result.json is an independently executed real Chrome run',
        originalUserIndexedDB='not accessed, modified, or independently backed up'))
    return int(any(r['exitCode'] for r in results) or any(not p['unchanged'] for p in preservation))

if __name__=='__main__':raise SystemExit(main())
