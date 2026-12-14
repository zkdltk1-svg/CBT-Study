"""Replace a running pre-update PWA at the same origin without touching a personal profile."""
import argparse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
from playwright.sync_api import sync_playwright

APP = Path(__file__).resolve().parents[1] / 'app'


def test(old_app, delivery):
    if old_app.resolve() == APP.resolve() or not (old_app / 'sw.js').is_file():
        raise ValueError('Provide an isolated copy of the previous app directory.')
    served = old_app

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(served), **kwargs)

        def log_message(self, *args):
            pass

        def end_headers(self):
            self.send_header('Cache-Control', 'no-cache')
            super().end_headers()

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f'http://127.0.0.1:{server.server_port}/'
    errors = []
    sitting = next(delivery.glob('*/2019-round1-80.zip'))

    def open_page():
        p = browser.new_context().new_page()
        p.set_default_timeout(30000)
        p.on('dialog', lambda d: d.accept())
        p.on('pageerror', lambda exc: errors.append(str(exc)))
        p.goto(origin)
        p.evaluate('async()=>await queue')
        return p

    def upload(p, path, op):
        p.evaluate("""()=>{let f=document.createElement('input');
          f.type='file'; f.id='upgrade-test'; document.body.append(f)}""")
        p.locator('#upgrade-test').set_input_files(str(path.resolve()))
        p.evaluate("""async op=>{let f=document.querySelector('#upgrade-test');
          try{await window[op](f.files[0])}finally{f.remove()}}""", op)

    def click(p, name):
        p.get_by_role('button', name=name, exact=True).click()
        p.evaluate('async()=>await queue')

    def rows(p):
        return p.evaluate("""()=>Object.fromEntries([...records].filter(
          ([key])=>key.startsWith('s:')||key.startsWith('n:')))""")

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='chrome', headless=True)
            p = open_page()
            p.wait_for_function("document.querySelector('#offline').dataset.ready==='1'")
            p.wait_for_function('navigator.serviceWorker.controller!==null')
            old_cache = p.evaluate('async()=>await caches.keys()')
            assert not p.evaluate("typeof learningSummary==='function'")
            upload(p, sitting, 'loadZip')
            click(p, '학습 시작')
            p.locator('[data-action=toggle-bookmark]').click()
            p.evaluate('async()=>await queue')
            click(p, '모르는 문제')
            click(p, '정답 확인')
            p.locator('#home').click()
            p.evaluate('async()=>await queue')
            before = rows(p)
            assert len(before) == 2
            assert p.evaluate('!!banks()[0].images')
            with p.expect_download() as saved:
                click(p, '전체 백업')
            legacy = saved.value.path()
            assert saved.value.suggested_filename.endswith('.backup.json')
            served = APP
            p.evaluate("""()=>{window.switchReady = false;
                navigator.serviceWorker.addEventListener('controllerchange',
                  ()=>{window.switchReady=true}, {once:true})}""")
            p.evaluate('async()=>{let reg=await navigator.serviceWorker.ready; await reg.update()}')
            p.wait_for_function("""async old=>{const current=await caches.keys();
              return current.some(c=>!old.includes(c)) && !current.some(c=>old.includes(c))}""",
                                arg=old_cache)
            p.wait_for_function("window.switchReady")
            p.reload()
            p.evaluate('async()=>await queue')
            assert p.evaluate("typeof learningSummary==='function'"), (errors,
                p.evaluate("""async()=>[await caches.keys(),[...document.scripts].map(s=>s.src.split('/').pop()),
                 document.querySelector('#status')?.textContent]"""))
            assert p.evaluate("db.version===1 && banks().length===1 && !!banks()[0].images")
            assert before == rows(p)
            p.evaluate('async()=>await inspectLibrary()')
            click(p, '저장 공간 최적화')
            assert p.evaluate('!banks()[0].images')
            assert before == rows(p)
            p.context.set_offline(True)
            p.reload()
            p.evaluate('async()=>await queue')
            p.evaluate('async()=>await inspectLibrary()')
            assert before == rows(p)
            p.locator('.session-list button').first.click()
            p.wait_for_function("document.querySelector('img.question')?.naturalWidth>0")
            assert p.evaluate("active().results[active().ids[0]]==='오답'")
            other = open_page()
            upload(other, legacy, 'restore')
            other.reload()
            other.evaluate('async()=>await queue')
            assert rows(other) == before
            assert other.evaluate('banks().length===1 && findOrphanedSessions(records).length===0')
            other.evaluate('async()=>await inspectLibrary()')
            p.context.close()
            other.context.close()
            browser.close()
            assert not errors, errors
            print('PASS previous cache and real format-1 bank, session, notes, legacy backup and offline optimization')
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('old_app', type=Path)
    parser.add_argument('delivery', type=Path)
    args = parser.parse_args()
    test(args.old_app, args.delivery)
