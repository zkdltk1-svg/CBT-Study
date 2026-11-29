"""Build resumable, unapproved per-sitting candidate crops from book survey."""
from v3.source_files import resolve_source
from v3.source_files import refresh_sources, image_files, excluded_tail
import argparse
import hashlib
import json
import os
import tempfile
import time
import uuid
from pathlib import Path

from PIL import Image
from v3.continuations import inspect
from v3.ownership import run as ownership
from v3.recover_questions import recover
from v3.refine_answer import refine
from v3.trim_solutions import trim
from v3.refine_glyph import refine as glyph
from v3.link_unresolved import recover as links
from v3.separate_overlap import separate
from v3.number_audit import retry as retry_numbers
from v3.quality_audit import run as audit_quality
from v3.candidate_integrity import inspect_manifest, fragment_context


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(source, markers, scan, catalog, output, start=1, count=None, number_templates=None, source_policy=None):
    source, output = source.resolve(), output.resolve()
    refresh_sources()
    number_templates = number_templates or markers.parent/'verified-digit-training'
    if source == output or source in output.parents:
        raise ValueError('output must be outside source')
    exams = json.loads(catalog.read_text(encoding='utf8'))['exams']
    if start < 1 or start > len(exams) or count is not None and count < 1:
        raise ValueError('invalid sitting selection')
    scan_config = json.loads((scan/'scan.json').read_text(encoding='utf8'))
    policy=json.loads(source_policy.read_text(encoding='utf8')) if source_policy else {'format':1,'excludedSources':[]}
    if policy.get('format')!=1:raise ValueError('unsupported source policy')
    exclusions={a['source']:a for a in policy['excludedSources']}
    if len(exclusions)!=len(policy['excludedSources']):raise ValueError('duplicate source exclusion')
    inventory={p.name:dict(relativePath=p.relative_to(source).as_posix(),sha256=digest(p)) for p in image_files(source)}
    code = [Path(__file__), *[Path(__file__).with_name(n) for n in
            ('ownership.py','continuations.py','recover_questions.py','refine_answer.py',
             'trim_solutions.py','refine_glyph.py','link_unresolved.py','continuation_gaps.py',
             'separate_overlap.py','survey.py','visual.py','number_audit.py',
             'quality_audit.py','candidate_integrity.py','answer_strokes.py','unmarked_explanation.py','source_files.py','terminal_recovery.py')]]
    signature = hashlib.sha256()
    signature.update(json.dumps(scan_config, sort_keys=True).encode('utf8'))
    signature.update(hashlib.sha256(catalog.read_bytes()).digest())
    signature.update(json.dumps(dict(inventory=inventory,policy=policy),sort_keys=True).encode('utf8'))
    training=markers/'manifest.json'
    native_sources=[]
    if training.exists():
        for entry in json.loads(training.read_text(encoding='utf8'))['templates']:
            if entry['file'].startswith(('answer-','choice-')):
                path=(resolve_source(source, entry['sourceFile'])).resolve()
                if source not in path.parents:raise ValueError('training source escapes input')
                native_sources.append(path)
    for path in code + sorted(markers.glob('*.png')) + ([training] if training.exists() else []) + sorted(set(native_sources)) + sorted(number_templates.glob('*.png')) + sorted(number_templates.glob('manifest.json')):
        signature.update(path.name.encode('utf8'))
        signature.update(hashlib.sha256(path.read_bytes()).digest())
    fingerprint = signature.hexdigest()
    output.mkdir(parents=True, exist_ok=True)
    metadata = output/'pipeline.json'
    config = {'format':1, 'fingerprint':fingerprint, 'approval':'REVIEW',
              'limitations':['exam and question ownership require source verification',
                             'missing numbers are not fabricated']}
    if metadata.exists() and json.loads(metadata.read_text(encoding='utf8')) != config:
        raise ValueError('pipeline configuration changed; use new output directory')
    if not metadata.exists():
        metadata.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding='utf8')
    (output/'source-inventory.json').write_text(json.dumps(dict(images=inventory,policy=policy),ensure_ascii=False,indent=2),encoding='utf8')
    end = min(len(exams), start-1+count) if count else len(exams)
    started = time.perf_counter()
    completed = reused = 0
    for index in range(start-1, end):
        exam = exams[index]
        records=[json.loads((scan/'pages'/f'{p:05}.json').read_text(encoding='utf8'))
                 for p in range(exam['startIndex'],exam['endBeforeNextHeading']+1)]
        if Path(records[0]['source']).name!=Path(exam['startFile']).name:
            raise ValueError('scan page indices do not match catalog; do not mix a new scan with an old catalog')
        present=[r['index'] for r in records if resolve_source(source,r['source']).is_file()]
        omitted=[];available=[]
        for record in records:
            path=resolve_source(source,record['source'])
            if not path.is_file():
                if excluded_tail(record,exam,exclusions,max(present,default=-1)):
                    omitted.append(dict(exclusions[record['source']],stage='source-inventory',action='explicit-non-question-tail-excluded'))
                    continue
                raise FileNotFoundError('source missing; page '+str(record['index'])+': '+record['source'])
            if digest(path)!=record['sourceSha256']:raise ValueError(f'source changed at page {record["index"]}')
            available.append(record)
        base = output/f"{index+1:02d}-{exam['year']}-round-{exam['roundPrinted'].replace(' ', '-')}"
        final = base/'candidate-bank'
        if (final/'manifest.json').exists():
            payload=json.loads((final/'manifest.json').read_text(encoding='utf8'))
            validation=inspect_manifest(final,payload)
            checked=final/'manifest.checked.json'
            checked.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf8')
            os.replace(checked,final/'manifest.json')
            reused += 1
            print(f"sitting {index+1}/{len(exams)} reused; concrete warnings={validation['warnings']}", flush=True)
            continue
        base.mkdir(parents=True, exist_ok=True)
        results = base/'visual.json'
        if not results.exists():
            pages=[]
            for record in available:
                pages.append({'index':record['index'],'file':record['source'],'numbers':record['numbers'],
                              'regions':record['regions'],'sequenceFindings':record['sequenceFindings']})
            pages,number_report=retry_numbers(source,markers,number_templates,pages,exam)
            results.write_text(json.dumps({'pages':pages,'numberAudit':number_report,'sourceExclusions':omitted,'status':'REVIEW'},ensure_ascii=False),encoding='utf8')
        number_report=json.loads(results.read_text(encoding='utf8'))['numberAudit']

        def stage_dir(name, callback):
            target=base/name
            if (target/'ownership.json').exists():
                return target
            if target.exists():
                raise ValueError(f'incomplete stage {target}; preserve it and resume with a new output')
            # A separate temporary sibling keeps an interrupted stage from
            # masquerading as complete; later runs can safely ignore it.
            tmp=base/f'.{name}-{uuid.uuid4().hex}'
            callback(tmp)
            os.replace(tmp,target)
            return target

        continuation=base/'continuations.json'
        if not continuation.exists():
            tmp=base/'continuations.tmp.json'
            if tmp.exists():
                raise ValueError('incomplete continuation stage; inspect before retry')
            inspect(source,markers,results,tmp)
            os.replace(tmp,continuation)
        o=stage_dir('ownership',lambda dst: ownership(source,markers,results,continuation,dst,
            exam['startIndex'],exam['endBeforeNextHeading'],.012,.002))
        r=stage_dir('recovery',lambda dst: recover(source,markers,results,o/'ownership.json',dst))
        a=stage_dir('answers',lambda dst: refine(source,r/'ownership.json',dst))
        t=stage_dir('trim',lambda dst: trim(source,a/'ownership.json',dst))
        g=stage_dir('glyph',lambda dst: glyph(source,markers,t/'ownership.json',dst))
        l=stage_dir('links',lambda dst: links(source,markers,results,g/'ownership.json',dst))
        f=stage_dir('overlap',lambda dst: separate(source,l/'ownership.json',dst))
        def quality_stage(dst):
            provisional=dst.with_name(dst.name+'-provisional')
            audit_quality(source,markers,results,f/'ownership.json',provisional)
            audited=json.loads((provisional/'ownership.json').read_text(encoding='utf8'))
            if any(w['code']=='printed-answer-in-question-image' for q in audited['questions'] for w in q['qualityWarnings']):
                split=dst.with_name(dst.name+'-overlap')
                separate(source,provisional/'ownership.json',split)
                audit_quality(source,markers,results,split/'ownership.json',dst)
                os.replace(provisional,dst/'prior-audit');os.replace(split,dst/'verified-overlap')
            else:os.replace(provisional,dst)
        qa=stage_dir('quality',quality_stage)
        if final.exists():
            raise ValueError('incomplete candidate bank; inspect before retry')
        tmp=Path(tempfile.mkdtemp(prefix='.candidate-bank-',dir=base))
        (tmp/'images').mkdir()
        data=json.loads((qa/'ownership.json').read_text(encoding='utf8'))
        manifest=[]
        for position,q in enumerate(data['questions']):
            entry={'year':exam['year'],'date':exam['examDatePrinted'],'round':exam['roundPrinted'],
                   'number':q['number'],'subject':None,'subjectStatus':'unverified',
                   'sourcePage':q['page'],'sourceFile':q['source'],'sourcePages':q['source_pages'],
                   'answerCandidate':q['answer'],'answerRegion':q['answer_region'],
                   'questionImages':[],'solutionImages':[],'issues':q['issues'],
                   'continuationWarnings':q.get('continuationWarnings',[]),
                   'qualityWarnings':q.get('qualityWarnings',[]),
                   'qualityHistory':q.get('qualityHistory',[]),'answerAudit':q.get('answerAudit'),
                   'qualityPassHistory':q.get('qualityPassHistory',[]),
                   'recoveryHistory':q.get('recoveryHistory',[]),
                   'qualityNotes':q.get('qualityNotes',[]),
                   'terminalRecoveryAttempt':q.get('terminalRecoveryAttempt'),
                   'status':'REVIEW','automaticApproval':False}
            for field,key in [('questionImages','question_regions'),('solutionImages','solution_regions')]:
                for part,area in enumerate(q[key]):
                    src=(resolve_source(source, area['source'])).resolve()
                    if source not in src.parents:
                        raise ValueError('source path escapes input')
                    record=json.loads((scan/'pages'/f"{area['page']:05}.json").read_text(encoding='utf8'))
                    if record['source'] != area['source'] or digest(src) != record['sourceSha256']:
                        raise ValueError('source provenance mismatch')
                    with Image.open(src) as im:
                        w,h=im.size
                        pixels=[round(v*(w if i%2==0 else h)) for i,v in enumerate(area['box'])]
                        if not (0<=pixels[0]<pixels[2]<=w and 0<=pixels[1]<pixels[3]<=h):
                            raise ValueError('invalid crop')
                        path=tmp/'images'/f'{position:04d}-{field}-{part}.png'
                        im.crop(tuple(pixels)).save(path)
                    entry[field].append({'path':f'images/{path.name}','sha256':digest(path),
                        'source':area['source'],'sourceSha256':record['sourceSha256'],
                        'sourceRelativePath':src.relative_to(source).as_posix(),
                        'page':area['page'],'pixelBox':pixels,'order':part,
                        'fragmentContext':fragment_context(q,key,part,(w,h))})
            manifest.append(entry)
        payload={'exam':exam,'status':'REVIEW','automaticApproval':0,'questions':manifest,
                 'sourceExclusions':omitted,
                 'numberAudit':number_report,
                 'limitations':['candidate crops may be incorrect or incomplete',
                                'subject and answer ownership not verified']}
        inspect_manifest(tmp,payload)
        (tmp/'manifest.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf8')
        os.replace(tmp,final)
        completed+=1
        print(f"sitting {index+1}/{len(exams)} candidates={len(manifest)} "
              f"elapsed={time.perf_counter()-started:.1f}s",flush=True)
    return {'completed':completed,'reused':reused,'sittings':len(exams),
            'elapsedSeconds':round(time.perf_counter()-started,2)}


def main():
    p=argparse.ArgumentParser()
    for name in ('source','markers','scan','catalog','output'):
        p.add_argument(name,type=Path)
    p.add_argument('--start',type=int,default=1)
    p.add_argument('--count',type=int)
    p.add_argument('--number-templates',type=Path,help='existing digit templates; default: markers sibling verified-digit-training')
    p.add_argument('--source-policy',type=Path,help='explicit hashed inventory of removed non-question trailing pages')
    a=p.parse_args()
    print(json.dumps(run(a.source,a.markers,a.scan,a.catalog,a.output,a.start,a.count,a.number_templates,a.source_policy)))


if __name__=='__main__':
    main()
