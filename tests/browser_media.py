"""Check storage rollback, deduplication and offline archive recovery in a clean browser."""
import argparse
from pathlib import Path
import threading
from playwright.sync_api import sync_playwright
from browser_bank_delete import QuietHandler, ThreadingHTTPServer


def main(delivery):
    server=ThreadingHTTPServer(('127.0.0.1',0),QuietHandler)
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    errors=[]
    def page():
        ctx=browser.new_context(viewport={'width':1366,'height':768})
        p=ctx.new_page()
        p.on('pageerror',lambda err:errors.append(str(err)))
        p.on('dialog',lambda d:d.accept())
        p.goto(f'http://127.0.0.1:{server.server_port}/')
        p.evaluate('async()=>await queue')
        return p

    def put(p,path,operation):
        p.evaluate("""()=>{let f=document.createElement('input');f.type='file';f.id='upload';document.body.append(f)}""")
        p.locator('#upload').set_input_files(str(path.resolve()))
        return p.evaluate("""async operation=>{
          const f=document.querySelector('#upload');
          try{return await window[operation](f.files[0])}finally{f.remove()}
        }""",operation)

    def click(p,label):
        p.get_by_role('button', name=label,exact=True).click()
        p.evaluate('async()=>await queue')

    def count(p):
        return p.evaluate("""async()=>{
          const {snapshot,assets}=await backupSnapshot(true);
          const first=banks()[0];
          return [snapshot.size, assets.size, first?Object.keys(first.hashes).length:0,all('b:').length,all('s:').length]
        }""")

    def saved(p):
        with p.expect_download() as result:
            click(p,'전체 백업')
        download=result.value
        assert download.suggested_filename.endswith('.cbtbackup')
        return download.path()

    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True)
            p=page()
            # Force the second blob write to fail in the browser's real transaction.
            # The simulated quota exception must roll back the first PNG and metadata.
            p.evaluate("""async()=>{
              const b=await convertMedia(await readBank(await (await fetch('sample.zip')).blob()));
              const original=IDBObjectStore.prototype.put;
              let writes=0, rejected=false;
              IDBObjectStore.prototype.put=function(value,key) {
                if (key?.startsWith('i:') && ++writes===2)
                  throw new DOMException('fixture','QuotaExceededError');
                return original.apply(this,arguments);
              };
              try { await commit([[bankKey(b),b]]); }
              catch { rejected=true; }
              finally { IDBObjectStore.prototype.put=original; }
              if (!rejected || writes!==2 || records.has(bankKey(b))) throw Error('rollback failed');
            }""")
            assert count(p)[1:]==[0,0,0,0]
            # Legacy rows are loaded unchanged, then converted only on request.
            p.evaluate("""async()=>{
              const b=await readBank(await (await fetch('sample.zip')).blob());
              const original=b.images;
              const before=JSON.stringify(b);
              const first=await convertMedia(b);
              const second=await convertMedia({...b,id:'other',title:'other'});
              await commit([[bankKey(first),first],[bankKey(second),second]]);
              if(JSON.stringify(b)!==before || b.images!==original) throw Error('mutated source');
              home();
            }""")
            first=count(p)
            assert first[3]==2 and first[1]<=first[2]
            click(p,'선택 문제은행 삭제')
            assert count(p)[1]==first[1]
            click(p,'저장 자료 검사')
            p.get_by_text('저장 자료 검사 통과',exact=False).first.wait_for()
            file=saved(p)
            assert file.read_bytes().startswith(b'CBT2\n')
            click(p,'선택 문제은행 삭제')
            assert count(p)[1:]==[0,0,0,0]
            p.evaluate("""()=>{window.rejectDamaged=async file=>{
              const cases=[file.slice(0,-1),new Blob([file.slice(0,-8),'xxxxxxxx']),new Blob([file,'x']),
                new Blob([file.slice(0,90),'xxxx',file.slice(94)])];
              for (const broken of cases) {
                let rejected=false;
                try{await restore(broken)}catch{rejected=true}
                if(!rejected) throw Error('corrupt backup accepted');
              }
            }}""")
            put(p,file,'rejectDamaged')
            assert count(p)[1:]==[0,0,0,0]
            put(p,file,'restore')
            assert count(p)[1]==first[1]
            p.evaluate("""async()=>{
              const b=banks()[0], key=imageKey(Object.values(b.hashes)[0]);
              await new Promise((ok,no)=>{
               const tx=db.transaction('items','readwrite');
               tx.oncomplete=ok;tx.onabort=no;
               tx.objectStore('items').delete(key);
              });
              try {await inspectLibrary()} catch {return}
              throw Error('missing image was not reported');
            }""")
            put(p,file,'restore')
            assert count(p)[1]==first[1]
            p.evaluate('async()=>await inspectLibrary()')
            p.context.close()
            if delivery:
                p=page()
                archive=next(delivery.glob('*2091.zip'))
                put(p,archive,'loadZip')
                assert p.evaluate("""()=>!banks()[0].images && ![...records.keys()].some(k=>k.startsWith('i:'))""")
                click(p,'학습 시작')
                click(p,'모르는 문제')
                if p.get_by_role('button',name='정답 확인',exact=True).count():
                    click(p,'정답 확인')
                p.evaluate('async()=>await change(s=>s.index=12)')
                original=p.evaluate('active().snapshot')
                p.reload()
                p.evaluate('async()=>await queue')
                assert p.evaluate('active().snapshot')==original
                p.locator('#home').click()
                p.evaluate('async()=>await queue')
                full=saved(p)
                backup_size=full.stat().st_size
                p2=page()
                p2.evaluate("()=>{window.inspectFile=file=>restore(file,true)}")
                put(p2,full,'inspectFile')
                assert '검사 통과' in p2.locator('#backup-result').inner_text()
                assert count(p2)[1:]==[0,0,0,0]
                put(p2,full,'restore')
                put(p2,full,'restore')
                assert count(p2)[3:]==[1,1]
                p.context.close()  # Drop the original download before re-opening the restored DB.
                assert not full.exists()
                p2.wait_for_function("document.querySelector('#offline').dataset.ready==='1'")
                p2.context.set_offline(True)
                p2.reload()
                p2.evaluate("async()=>await queue")
                p2.evaluate('async()=>await inspectLibrary()')
                p2.locator('.session-list button').first.click()
                p2.wait_for_function("document.querySelector('img.question')?.naturalWidth>0")
                assert p2.evaluate("active().index")==12
                assert p2.evaluate("active().snapshot")==original
                assert p2.evaluate("active().results[active().ids[0]]")=='오답'
                p2.locator('#home').click()
                p2.evaluate('async()=>await queue')
                print('ZIP bytes',archive.stat().st_size,'backup bytes',backup_size,'assets',count(p2)[1])
                click(p2,'선택 문제은행 삭제')
                assert count(p2)[1:]==[0,0,0,0]
                assert not p2.evaluate("""()=>new Promise(resolve=>{
                  const r=db.transaction('items').objectStore('items').getAllKeys();
                  r.onsuccess=()=>resolve(r.result.some(k=>k.startsWith('r:')))
                })""")
                p2.context.close()
            browser.close()
            assert not errors,errors
            print('PASS shared PNG retention, last-reference cleanup, archive checks and recovery')
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--delivery',type=Path)
    main(parser.parse_args().delivery)
