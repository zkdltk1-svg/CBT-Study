"""Frozen original-content checks plus concrete residual-warning expectations."""
import argparse
import json
from pathlib import Path
from v3.check_quality_regression import run as content_checks


def run(truth_path,batch):
    result=content_checks(truth_path,batch)
    truth=json.loads(truth_path.read_text(encoding='utf8'));cache={}
    for case,row in zip(truth['cases'],result['results']):
        folder=case['folder']
        if folder not in cache:
            base=batch/folder
            cache[folder]=({q['number']:q for q in json.loads((base/'quality/ownership.json').read_text(encoding='utf8'))['questions']},
                {q['number']:q for q in json.loads((base/'candidate-bank/manifest.json').read_text(encoding='utf8'))['questions']})
        raw,exported=(c[case['number']] for c in cache[folder])
        codes={w['code'] for key in ('qualityWarnings','artifactWarnings') for w in exported.get(key,[])}
        if exported.get('continuationWarnings'):codes.add('continuation-unresolved')
        if codes!=set(case['expectedWarningCodes']):row['errors'].append('concrete-warnings:'+','.join(sorted(codes)))
        if raw.get('qualityNotes',[])!=exported.get('qualityNotes',[]):row['errors'].append('notes-not-exported')
        if raw.get('qualityPassHistory',[])!=exported.get('qualityPassHistory',[]):row['errors'].append('prior-audit-not-exported')
        if raw.get('terminalRecoveryAttempt')!=exported.get('terminalRecoveryAttempt'):row['errors'].append('terminal-retry-not-exported')
        for code in case.get('requiredPriorWarningCodes',[]):
            if not any(w['code']==code for h in exported.get('qualityPassHistory',[]) for w in h['warnings']):
                row['errors'].append('missing-resolved-warning-history:'+code)
        for kind in case.get('requiredQualityChanges',[]):
            changes=exported.get('qualityHistory',[])+[c for h in exported.get('qualityPassHistory',[]) for c in h['changes']]
            if not any(c['type']==kind for c in changes):row['errors'].append('missing-quality-change-history:'+kind)
        row.update(classification=case['classification'],role=case['role'],passed=not row['errors'])
    result['passed']=sum(r['passed'] for r in result['results'])
    result['skipped']=0
    result['warningTargets']=sum(c['role']=='warning-target' for c in truth['cases'])
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('truth',type=Path);p.add_argument('batch',type=Path);p.add_argument('--output',type=Path)
    a=p.parse_args();result=run(a.truth,a.batch)
    if a.output:
        with a.output.open('x',encoding='utf8') as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps(result,ensure_ascii=False));raise SystemExit(result['passed']!=result['total'])
