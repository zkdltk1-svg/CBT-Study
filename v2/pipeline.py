import argparse
import collections
import copy
import json
import os
from pathlib import Path
import time
import uuid
from bank import ROOT, export, fingerprint, open_document, project, save_json
from . import VERSION
from .engines import Engines, environment
from .extract import extract_page
from .ollama_local import LocalAI
from .profiles import create_profile, save_profile, survey_page
from .quality import validate, validate_book
from .store import Store, digest
from .vision import landmarks
from .semantics import analyze,enrich_representatives


class Metrics:
    def __init__(self):
        self.started=time.monotonic();self.samples=[]
        try:
            import psutil
            self.process=psutil.Process();self.process.cpu_percent()
        except ImportError:self.process=None

    def sample(self):
        if not self.process:return
        processes=[self.process]+self.process.children(recursive=True)
        try:
            rss=sum(p.memory_info().rss for p in processes)
            self.samples.append(dict(seconds=time.monotonic()-self.started,rssBytes=rss,
                                     cpuPercent=self.process.cpu_percent()))
        except Exception:pass

    def report(self,pages):
        elapsed=time.monotonic()-self.started
        return dict(elapsedSeconds=elapsed,processedPages=pages,secondsPerPage=elapsed/pages if pages else None,
            peakSampledRAMBytes=max((s['rssBytes'] for s in self.samples),default=None),
            meanParentCPUPercent=sum(s['cpuPercent'] for s in self.samples)/len(self.samples) if self.samples else None,
            gpuProcessing=False,gpuUtilization=None,vramBytes=None,
            limitations=['sampled parent CPU; child OCR CPU not included','GPU not sampled','cache-inclusive wall time'],
            samples=self.samples)


class Job:
    def __init__(self,pdf,progress=None,cancel=None):
        self.pdf=Path(pdf).resolve();self.pdf_hash=fingerprint(self.pdf)
        self.folder=ROOT/'private/v2'/self.pdf_hash[:16]
        self.store=Store(self.folder);self.engines=Engines(self.store,self.pdf_hash,self.pdf)
        self.notify=progress or (lambda obj:print(json.dumps(obj,ensure_ascii=False),flush=True))
        self.cancel=cancel or (lambda:False)
        self.metrics=Metrics();self.ai=LocalAI();self.ai.disabled_reason='Disabled by CBT-Study policy: no local or external LLM use';self.processed=0
        self.path=self.folder/'project.json'
        if self.path.exists():
            self.proj=json.loads(self.path.read_text(encoding='utf8'))
            if self.proj['pdfId']!=self.pdf_hash:raise ValueError('원본 해시 불일치')
            self.proj['pdf']=str(self.pdf)
        else:
            self.proj=project(self.pdf);self.proj['id']=str(uuid.uuid5(uuid.NAMESPACE_URL,'cbt-v2:'+self.pdf_hash))
            self.proj['pipelineVersion']=VERSION
        self.started=time.monotonic()

    def emit(self,stage,page,total,error=None):
        qs=self.proj['questions'];elapsed=time.monotonic()-self.started
        obj=dict(stage=stage,page=page,totalPages=total,questions=len(qs),
                 approved=sum(q['status']=='ready' for q in qs),
                 reprocessing=sum(bool(q.get('retry')) for q in qs),
                 unresolved=sum(q['status']!='ready' for q in qs),elapsedSeconds=elapsed,
                 etaSeconds=(elapsed/self.processed*(total-page)) if self.processed and stage=='문항 추출 및 검증' else None,error=error)
        save_json(self.folder/'status.json',obj);self.notify(obj)

    def checkpoint(self,stage):
        if stage=='extracting':
            self.store.put('checkpoint',dict(stage=stage,cursor=self.proj['cursor']))
            # Page extraction/context is already committed in SQLite. Avoid
            # rewriting every question to JSON once per page on thousand-page books.
            if self.proj['cursor']%10!=1:return
        self.proj['v2stage']=stage;save_json(self.path,self.proj)

    def run(self,retry=True,export_banks=True):
        import msvcrt
        lock=open(self.folder/'job.lock','a+b')
        lock.seek(0);lock.write(b'0');lock.flush();lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            lock.close();self.engines.close();self.store.close()
            raise RuntimeError('이 교재의 다른 자동 변환 작업이 실행 중입니다.')
        doc=None
        try:
            doc=open_document(self.proj)
            total=len(doc);self.total_pages=total;pages=[]
            for n in range(1,total+1):
                if self.cancel():self.checkpoint('paused-survey');return self.proj
                info=self.store.get('survey-v2:'+str(n))
                if info is None:
                    info=survey_page(doc,n);self.store.put('survey-v2:'+str(n),info)
                pages.append(info)
                if n%25==0:self.emit('전체 페이지 구조 분석',n,total)
            if (self.folder/'profile.json').exists():
                profile=json.loads((self.folder/'profile.json').read_text(encoding='utf8'))
            else:profile=create_profile(self.pdf_hash,self.pdf.stem,pages)
            profile['pages']=pages
            save_profile(self.folder/'profile.json',profile)
            save_json(self.folder/'environment.json',environment())
            self.proj['profilePath']=str(self.folder/'profile.json')
            advisory_key='ai-profile:'+digest([self.pdf_hash,profile['version'],profile['rules']])
            advisory=self.store.get(advisory_key)
            if advisory is None:
                advisory=[]
                reps=profile['representatives']
                selected=[reps[len(reps)//2],reps[min(len(reps)-1,3*len(reps)//4)]]
                for representative in sorted(set(selected)):
                    if self.cancel():break
                    self.emit('대표 페이지 구조 보조 분석',0,total)
                    try:
                        result=self.engines.rows(doc,representative,width=profile['rules']['ocr']['width'])
                        suggestion=self.ai.analyze(result['rows'],['교재 편집 구조와 문제·해설 표식의 불확실성을 분류. 정답 생성 또는 확정 금지.'])
                    except Exception as err:suggestion=dict(available=False,error='representative OCR: '+str(err))
                    advisory.append(dict(page=representative,**suggestion))
                    if not suggestion['available']:break
                if advisory and all(a['available'] for a in advisory):self.store.put(advisory_key,advisory)
            profile['aiAdvisory']=advisory
            save_profile(self.folder/'profile.json',profile)
            context={};existing={q['id']:q for q in self.proj['questions']}
            failed=[];ledger=[]
            for n,info in enumerate(pages,1):
                if self.cancel():self.checkpoint('paused-extract');return self.proj
                key='extract:'+digest([self.pdf_hash,n,profile['version'],profile['rules'],context,'extract-v6'])
                cached=self.store.get(key)
                try:
                    if cached is None:
                        result=self.engines.rows(doc,n,width=profile['rules']['ocr']['width'])
                        visual=landmarks(doc,n,self.store,self.pdf_hash)
                        qs,next_context=extract_page(n,result,info,profile,context,visual=visual)
                        cached=dict(questions=qs,context=next_context,engine=result['engine'],semantics=analyze(result['rows'],info,qs))
                        self.store.put(key,cached)
                    context=cached['context']
                    info.update(cached.get('semantics',{}))
                    # Retire obsolete machine candidates from this page when rules
                    # change. Human edits and approved identities survive unchanged.
                    existing={qid:q for qid,q in existing.items() if q['page']!=n or
                              q.get('manualEdited') or q['status']=='ready'}
                    for q in cached['questions']:
                        # Preserve user corrections/ready questions across interrupted runs.
                        previous=existing.get(q['id'])
                        if previous and (previous.get('manualEdited') or previous['status']=='ready'):q=previous
                        else:validate(q)
                        existing[q['id']]=q
                    count=len(cached['questions'])
                    ledger.append(dict(page=n,candidates=count,engine=cached['engine'],
                        state='extracted-unverified' if count else 'no-candidates-unverified',
                        expectedCount=None,coverageVerified=False))
                except Exception as err:
                    failed.append(dict(page=n,error=str(err)))
                    ledger.append(dict(page=n,state='engine-error',error=str(err),coverageVerified=False))
                self.proj['questions']=list(existing.values());self.proj['cursor']=n+1
                self.proj['pageLedger']=ledger;self.proj['engineErrors']=failed
                self.processed+=1;self.metrics.sample();self.checkpoint('extracting')
                self.emit('문항 추출 및 검증',n,total,failed[-1]['error'] if failed and failed[-1]['page']==n else None)
            if retry:
                targets=[q for q in self.proj['questions'] if q['status']!='ready' and not q.get('manualEdited')]
                for i,q in enumerate(targets,1):
                    if self.cancel():self.checkpoint('paused-retry');return self.proj
                    self.retry_question(doc,q,profile,pages[q['page']-1])
                    self.checkpoint('reprocessing');self.emit(f'오류 문항 선택적 재처리 ({i}/{len(targets)})',total,total)
            summary=validate_book(self.proj['questions'], project=self.proj)
            enrich_representatives(profile);save_profile(self.folder/'profile.json',profile)
            summary.update(totalPages=total,engineErrors=failed,
                           sourceHashUnchanged=fingerprint(self.pdf)==self.pdf_hash,
                           independentGroundTruthSamples=0,measuredAccuracy=None,
                           autoApprovalRate=0, automaticallyApproved=0,
                           retainedApproved=summary['approved'])
            if not summary['sourceHashUnchanged']:raise RuntimeError('원본 해시 변경 감지: 내보내기 중단')
            save_json(self.folder/'validation.json',summary)
            save_json(self.folder/'unresolved.json',[dict(id=q['id'],number=q['number'],page=q['page'],areas=q['areas'],
                answer=q['answer'],validation=q.get('validation'),retry=q.get('retry',[])) for q in self.proj['questions'] if q['status']!='ready'])
            save_json(self.folder/'performance.json',self.metrics.report(total))
            self.checkpoint('extracted-unverified')
            if export_banks and self.proj['questions']:self.export_groups()
            self.metrics.sample()
            save_json(self.folder/'performance.json',self.metrics.report(total))
            self.emit('변환 종료 · 미확정 항목은 보류',total,total)
            return self.proj
        finally:
            self.engines.close()
            if doc is not None:doc.close()
            self.store.close()
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_UNLCK,1);lock.close()

    def retry_question(self,doc,q,profile,info):
        if q['status']=='ready' or q.get('manualEdited'):return
        previous_state=q.get('retryState',{})
        if previous_state.get('stopped') and previous_state.get('profileVersion')==profile['version']:return
        attempts=q.setdefault('retry',[])
        limit=profile['rules']['validation']['max_attempts'];stale=0
        for stage in range(len(attempts)+1,limit+1):
            if self.cancel():break
            before=validate(q)['issues'];record=dict(stage=stage,before=before)
            try:
                if stage in (1,2,3):
                    boxes=[box for page,box in q['areas']+q['solutions'] if page==q['page']]
                    left=min(b[0] for b in boxes);top=min(b[1] for b in boxes)
                    right=max(b[2] for b in boxes);bottom=max(b[3] for b in boxes)
                    clip=[max(0,left-.015),max(0,top-.02),min(1,right+.015),min(1,max(bottom,top+.1)+.02)]
                    result=self.engines.rows(doc,q['page'],width=2600 if stage<3 else 3000,
                        variant=0 if stage==1 else stage-1,force_ocr=True,
                        engine='tesseract' if stage==1 and environment()['tesseract'] else 'windows-ko',clip=clip)
                    candidates,_=extract_page(q['page'],result,info,profile,{k:q[k] for k in ('year','round','subject')})
                    matching=[c for c in candidates if c['number']==q['number']]
                    record.update(engine=result['engine'],independent=result['engine']!=q['provenance']['engine'],
                                  candidates=len(matching),rotation=result['rotation'])
                    # A retry can add conflicting evidence, but cannot silently replace a source answer/crop.
                    for candidate in matching:
                        old=q['provenance']['answerEvidence']
                        for ev in candidate['provenance']['answerEvidence']:
                            if ev not in old:old.append(ev)
                    values={ev['value'] for ev in q['provenance']['answerEvidence']}
                    if q['type']=='choice' and len(values)==1 and next(iter(values)) in q['options'] and q['answer']['kind']=='unknown':
                        q['answer']=dict(kind='single',ids=list(values),page=q['page'])
                elif stage==4:
                    result=self.engines.rows(doc,q['page'])
                    record['advisory']=self.ai.analyze(result['rows'],before)
                else:record['profileVersion']=profile['version']
                after=validate(q)['issues'];record['after']=after
                record['outcome']='improved' if len(after)<len(before) else 'no-improvement'
                stale=stale+1 if record['outcome']=='no-improvement' else 0
            except Exception as err:
                record.update(error=str(err),outcome='engine-failure');stale+=1
            attempts.append(record)
            if q['status']=='ready' or stale>=profile['rules']['validation']['stop_no_improvement']:break
        q['retryState']=dict(profileVersion=profile['version'],stopped=True,
                             reason='passed' if q['status']=='ready' else 'no-improvement' if stale>=2 else 'attempt-limit',
                             attempts=len(attempts))

    def export_groups(self):
        groups=collections.defaultdict(list)
        for q in self.proj['questions']:groups[tuple(str(q[k]) for k in ('year','round','subject'))].append(q)
        out=self.folder/'banks';out.mkdir(exist_ok=True)
        manifest=[]
        parts=sum((len(qs)+39)//40 for qs in groups.values())
        for key,qs in sorted(groups.items()):
            # Bound file size and peak app-import memory; split again after 40 questions.
            for offset in range(0,len(qs),40):
                part=copy.copy(self.proj);part['questions']=qs[offset:offset+40]
                part['id']=str(uuid.uuid5(uuid.UUID(self.proj['id']),json.dumps([key,offset],ensure_ascii=False)))
                part['title']=self.proj['title']+' · '+' / '.join(key)+f' · {offset//40+1}'
                stem=digest([key,offset])[:16]
                cache_key='export:'+stem+'.zip'
                signature=digest(part['questions'])
                existing=self.store.get(cache_key)
                old=existing if isinstance(existing,dict) else {}
                version=max(int(part['version']),old.get('version',1))
                path=out/(stem+'.zip' if version==1 else f'{stem}-v{version}.zip')
                if (old.get('signature')!=signature or not path.is_file()
                        or fingerprint(path)!=old.get('sha256')):
                    while path.exists():
                        version+=1
                        path=out/f'{stem}-v{version}.zip'
                    part['version']=version
                    export(part,path)
                    self.store.put(cache_key,dict(version=version,signature=signature,sha256=fingerprint(path)))
                name=path.name
                manifest.append(dict(file=name,questions=len(part['questions']),approved=sum(q['status']=='ready' for q in part['questions'])))
                self.metrics.sample()
                self.emit(f'회차·과목별 ZIP 저장 ({len(manifest)}/{parts})',self.total_pages,self.total_pages)
        save_json(self.folder/'bank-index.json',manifest)


def record_correction(folder,before,after):
    folder=Path(folder);path=folder/'correction-candidates.json'
    records=json.loads(path.read_text(encoding='utf8')) if path.exists() else []
    fields=['areas','solutions','answer','year','round','subject','number','options']
    changed=[k for k in fields if before.get(k)!=after.get(k)]
    if changed:
        records.append(dict(questionId=after['id'],cause=before.get('validation',{}).get('issues',['manual-correction']),
            rules=before.get('provenance',{}).get('ruleIds',[]),changedFields=changed,
            before={k:before.get(k) for k in changed},after={k:after.get(k) for k in changed},
            state='candidate-requires-independent-holdout',applied=False))
        save_json(path,records)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('pdf',type=Path);parser.add_argument('--retry',action='store_true');parser.add_argument('--no-retry',action='store_true');parser.add_argument('--no-export',action='store_true')
    args=parser.parse_args();Job(args.pdf).run(retry=not args.no_retry,export_banks=not args.no_export)
