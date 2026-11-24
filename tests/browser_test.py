"""python -m pip install playwright; python -m playwright install chromium webkit"""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
def check(browser,url):
    with tempfile.TemporaryDirectory() as out:
        context=browser.new_context(accept_downloads=True)
        page=context.new_page()
        page.on('dialog',lambda dialog:dialog.accept())
        page.goto(url);page.get_by_text('오프라인 앱 준비 완료').wait_for()
        page.get_by_role('button',name='예제 가져오기').click()
        page.get_by_role('button',name='학습 시작',exact=True).click()
        page.get_by_role('button',name='1번',exact=True).click()
        page.get_by_role('button',name='정답 확인',exact=True).click()
        page.get_by_role('heading',name='오답 · 정답 및 해설').wait_for()
        page.locator('#home').click()
        page.get_by_label('복습 범위').select_option('wrong')
        page.get_by_role('button',name='학습 시작',exact=True).click()
        assert '1 / 1' in page.locator('section h2').first.inner_text()
        page.locator('#home').click()
        page.get_by_role('button',name='모의시험 시작').click()
        page.get_by_role('button',name='2번',exact=True).click()
        page.get_by_role('button',name='다음 →').click()
        page.wait_for_function('active()?.index===1')
        for width,height in [(345,840),(800,900),(1024,1366),(1366,1024),(520,950),(1440,900)]:
            page.set_viewport_size({'width':width,'height':height})
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            assert page.evaluate("active().answers['demo-1']===2")
        context.set_offline(True);page.reload()
        page.get_by_role('heading',name='모의시험',exact=True).wait_for()
        assert page.locator('img.question').first.evaluate('img=>img.complete && img.naturalWidth>0')
        assert page.get_by_text('정답 및 해설',exact=False).count()==0
        page.evaluate('change(s=>s.deadline=Date.now()-1)')
        page.get_by_role('heading',name='풀이 결과',exact=True).wait_for()
        assert page.evaluate("active().results['demo-2']==='미응답'")
        page.locator('#home').click()
        with page.expect_download() as info:page.get_by_role('button',name='전체 백업',exact=True).click()
        path=Path(out)/'full.json';info.value.save_as(path);context.close()
        context=browser.new_context();page=context.new_page();page.on('dialog',lambda dialog:dialog.accept())
        page.goto(url);page.get_by_role('button',name='백업 복원').wait_for()
        for _ in range(2):
            with page.expect_file_chooser() as chooser:page.get_by_role('button',name='백업 복원').click()
            chooser.value.set_files(str(path))
            page.wait_for_function("all('s:').length===3")
        assert page.evaluate("all('b:').length") == 1
        context.close()

if __name__=='__main__':
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(ROOT/'app')))
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    failed=[]
    try:
        with sync_playwright() as pw:
            for engine in (pw.chromium,pw.webkit):
                try:
                    browser=engine.launch()
                    try:check(browser,'http://127.0.0.1:%d/'%server.server_port)
                    finally:browser.close()
                    print(engine.name,'PASS')
                except Exception as err:failed.append(engine.name);print(engine.name,'FAIL',err)
    finally:server.shutdown()
    raise SystemExit(int(bool(failed)))
