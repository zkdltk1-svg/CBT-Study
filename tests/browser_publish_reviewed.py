"""A new converter collection must round-trip in an empty, offline-capable Chrome profile."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import threading

from playwright.sync_api import sync_playwright, expect
from browser_bank_delete import QuietHandler, ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from publish_reviewed import publish
from test_v7_review import fixture


def run():
    server = ThreadingHTTPServer(('127.0.0.1', 0), QuietHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    errors = []

    def click(name):
        page.get_by_role('button', name=name, exact=True).click()
        page.evaluate('async()=>await queue')

    def upload(paths):
        page.evaluate("""()=>{const f=document.createElement('input');
          f.type='file'; f.id='uploadFixture'; f.multiple=true; document.body.append(f)}""")
        page.locator('#uploadFixture').set_input_files([str(path) for path in paths])
        page.evaluate("""async()=>{const f=document.getElementById('uploadFixture');
           try{await loadZips(f.files)} finally {f.remove()}}""")

    try:
        with TemporaryDirectory() as tmp, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='chrome', headless=True)
            for pdf in [False, True]:
                root = Path(tmp) / ('pdf' if pdf else 'jpg')
                root.mkdir()
                proj = fixture(root, pdf=pdf)
                result = publish(proj, root / 'out', ['sitting', 'year', 'book'])
                paths = {scope: [root / 'out' / e['file'] for e in result['files'] if e['scope'] == scope]
                         for scope in ['sitting', 'year', 'book']}
                context = browser.new_context()
                page = context.new_page()
                page.on('dialog', lambda d: d.accept())
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.set_default_timeout(10000)
                page.goto(f'http://127.0.0.1:{server.server_port}/')
                page.evaluate('async()=>await queue')
                upload([paths['sitting'][0]])
                assert page.evaluate('banks()[0].questions.length') == 2
                click('학습 시작')
                click('1번')
                click('정답 확인')
                page.get_by_placeholder('이 문항에 메모 남기기').fill('합성 필기 검수 메모')
                page.evaluate('async()=>await queue')
                page.locator('#home').click()
                page.evaluate('async()=>await queue')
                upload(paths['book'])
                upload(paths['sitting'] + paths['year'])
                assert page.evaluate('banks().length === 1 && banks()[0].questions.length === 3')
                first = proj['questions'][0]['id']
                assert page.evaluate("id=>historyFor(banks()[0]).get(id)?.latest", first) == '정답'
                assert page.evaluate("id=>linkedNote(banks()[0].id,id).memo", first) == '합성 필기 검수 메모'
                assert page.evaluate("id=>!banks()[0].questions.some(q=>q.id===id)", proj['questions'][2]['id'])
                page.evaluate('async()=>await navigator.serviceWorker.ready')
                context.set_offline(True)
                page.reload()
                page.evaluate('async()=>await queue')
                expect(page.locator('.session-list button')).to_have_count(1)
                page.locator('.session-list button').first.click()
                page.evaluate('async()=>await queue')
                expect(page.locator('.memo')).to_have_value('합성 필기 검수 메모')
                page.wait_for_function("document.querySelector('.exp-stage img')?.naturalWidth>0")
                assert page.evaluate('findOrphanedSessions(records).length') == 0
                context.close()
            browser.close()
        assert not errors, errors
        print('PASS JPG and PDF -> scoped editions -> Chrome, combined records and offline images')
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


if __name__ == '__main__':
    run()
