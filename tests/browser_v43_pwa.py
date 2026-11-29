"""Real HTTP old-worker to new-worker upgrade; synthetic records, isolated Chrome.

Requires saved old app assets and existing export-test ZIPs. No personal profile
or learning-bank approval is used. The OS install shortcut itself is not tested.
"""
import argparse
import base64
import hashlib
import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]


def run(old_app, cases_path, output):
    if output.exists():raise ValueError('output exists')
    old_app=old_app.resolve();new_app=ROOT/'app'
    for name in ('sw.js','app.js','archive.js','index.html','sample.zip'):
        if not (old_app/name).exists():raise FileNotFoundError(old_app/name)
    assert '-2' in (old_app/'sw.js').read_text() and '-3' in (new_app/'sw.js').read_text()
    assert 'auditAllowsStudy' not in (old_app/'app.js').read_text(encoding='utf8')
    served={'path':old_app,'requests':[]}

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(served['path']),**kwargs)
        def log_message(self,*args):pass
        def end_headers(self):
            self.send_header('Cache-Control','no-store');super().end_headers()
        def do_GET(self):
            served['requests'].append(dict(path=self.path,version='old' if served['path']==old_app else 'new'))
            super().do_GET()

    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    url=f'http://127.0.0.1:{server.server_port}/';errors=[];results=[]
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,timeout=20000)
            try:
                context=browser.new_context();page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
                page.on('dialog',lambda d:d.accept());page.goto(url);page.wait_for_function('!!db')
                page.wait_for_function('!!navigator.serviceWorker.controller')
                assert page.evaluate("caches.has('cbt-/-2')")
                assert page.evaluate("typeof auditAllowsStudy==='undefined'")
                page.get_by_role('button',name='예제 가져오기',exact=True).click()
                page.get_by_role('button',name='학습 시작',exact=True).click()
                page.get_by_placeholder('이 문항에 메모 남기기').fill('SYNTHETIC PWA UPGRADE NOTE')
                page.wait_for_function("[...records.values()].some(v=>v?.memo==='SYNTHETIC PWA UPGRADE NOTE')")
                answer=page.evaluate('active().snapshot[active().ids[0]].answer.ids[0]')
                page.get_by_role('button',name=f'{answer}번',exact=True).click()
                page.get_by_role('button',name='정답 확인',exact=True).click()
                page.get_by_role('heading',name='정답 · 정답 및 해설',exact=True).wait_for()
                # Simulate an audited unresolved item already present in the old
                # DB, which did not enforce audit metadata. No real user data.
                page.evaluate("""async()=>{
                    const b=structuredClone(banks()[0]);b.id='synthetic-unresolved';b.title='TEST ONLY';
                    b.questions=b.questions.slice(0,1);b.questions[0].sourceReviewAudit={policy:'source-bound-v1',status:'REVIEW',unresolved:['test-conflict']};
                    await commit([[bankKey(b),b]]);
                }""")
                before=page.evaluate("JSON.stringify([...records].filter(([k])=>k.startsWith('n:')||k.startsWith('s:')||k.startsWith('b:')).sort(([a],[b])=>a.localeCompare(b)))")
                served['path']=new_app
                page.evaluate("""async()=>{
                    const changed=new Promise(resolve=>navigator.serviceWorker.addEventListener('controllerchange',resolve,{once:true}));
                    const r=await navigator.serviceWorker.getRegistration();await r.update();await changed;
                }""")
                page.wait_for_function("async()=>{const c=await caches.open('cbt-/-3');return !!await c.match('app.js')}")
                page.reload();page.wait_for_function("!!db && typeof auditAllowsStudy==='function'")
                # Check the scripts actually loaded through the new worker.
                for name in ('app.js','archive.js','sw.js'):
                    actual=page.evaluate('async p=>await(await fetch(p)).text()',name)
                    assert hashlib.sha256(actual.encode()).hexdigest()==hashlib.sha256((new_app/name).read_bytes()).hexdigest(),name

                def check(phase):
                    assert before==page.evaluate("JSON.stringify([...records].filter(([k])=>k.startsWith('n:')||k.startsWith('s:')||k.startsWith('b:')).sort(([a],[b])=>a.localeCompare(b)))")
                    state=page.evaluate("""()=>{const bad=banks().find(b=>b.id==='synthetic-unresolved').questions[0];
                        const s=all('s:')[0],good=records.get(s.bank).questions.find(q=>q.id===s.ids[0]);
                        return {badEligible:studyEligible(bad),badGrade:grade(bad,bad.answer.ids[0]),
                        normalGrade:grade({...good,answer:s.snapshot[good.id].answer},s.answers[good.id]),
                        snapshot:s.snapshot,results:s.results,memos:all('n:')}}""")
                    assert not state['badEligible'] and state['badGrade']=='채점 제외' and state['normalGrade']=='정답'
                    return dict(phase=phase,recordsPreserved=True,**state)
                results.append(check('updated-online'))
                context.set_offline(True);page.reload();page.wait_for_function("!!db && typeof auditAllowsStudy==='function'")
                results.append(check('updated-offline'))
                page.evaluate("()=>{selected=banks().find(b=>b.id!=='synthetic-unresolved').id;home()}")
                page.get_by_role('button',name='학습 시작',exact=True).click()
                offline_answer=page.evaluate('active().snapshot[active().ids[0]].answer.ids[0]')
                page.get_by_role('button',name=f'{offline_answer}번',exact=True).click()
                page.get_by_role('button',name='정답 확인',exact=True).click()
                page.get_by_role('heading',name='정답 · 정답 및 해설',exact=True).wait_for()
                assert page.evaluate('active().results[active().ids[0]]')=='정답'
                results.append(dict(phase='updated-offline-ui-study',grade='정답'))
                assert not errors,errors
                context.close()
                # Exercise import validation and real UI grading, served over
                # HTTP with updated assets, in a fresh DB for each ZIP.
                for case in json.loads(cases_path.read_text(encoding='utf8')):
                    ctx=browser.new_context();p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)))
                    p.on('dialog',lambda d:d.accept());p.goto(url);p.wait_for_function('!!db')
                    encoded=base64.b64encode(Path(case['path']).read_bytes()).decode()
                    result=p.evaluate("""async d=>{try{await loadZip(await(await fetch('data:application/zip;base64,'+d)).blob());return {imported:true}}catch(e){return {imported:false,error:String(e)}}}""",encoded)
                    assert result['imported']==case['allowed'],(case,result)
                    if case['allowed']:
                        answer=p.evaluate('banks()[0].questions.find(studyEligible).answer.ids[0]')
                        p.get_by_role('button',name='학습 시작',exact=True).click()
                        p.get_by_role('button',name=f'{answer}번',exact=True).click()
                        p.get_by_role('button',name='정답 확인',exact=True).click()
                        p.get_by_role('heading',name='정답 · 정답 및 해설',exact=True).wait_for()
                        result['grade']=p.evaluate('active().results[active().ids[0]]');assert result['grade']=='정답'
                    else:assert p.evaluate('banks().length')==0
                    results.append(dict(case=Path(case['path']).name,**result));ctx.close()
                assert not errors,errors
            finally:browser.close()
    finally:server.shutdown();server.server_close();thread.join(timeout=5)
    result=dict(status='PASS',isolation='fresh nonpersistent Chrome contexts; localhost HTTP; synthetic records only',
        workerUpgrade='actual saved -2 assets to current -3 assets',osInstallShortcutTested=False,
        results=results,requests=served['requests'],errors=errors)
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(dict(status=result['status'],checks=len(results)),ensure_ascii=False))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('old_app',type=Path);p.add_argument('cases',type=Path);p.add_argument('output',type=Path)
    a=p.parse_args();run(a.old_app,a.cases,a.output)
