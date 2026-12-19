"""Study recommendations, grading, memos and backup round-trip in isolated contexts."""
import shutil
from pathlib import Path
import threading
from playwright.sync_api import sync_playwright,expect
from browser_bank_delete import QuietHandler,ThreadingHTTPServer


def run():
    host=ThreadingHTTPServer(('127.0.0.1',0),QuietHandler)
    thread=threading.Thread(target=host.serve_forever,daemon=True)
    thread.start()
    errors=[]
    def open_page(width):
        page=browser.new_context(viewport={'width':width,'height':850}).new_page()
        page.set_default_timeout(8000)
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('dialog',lambda d:d.accept())
        page.goto(f'http://127.0.0.1:{host.server_port}/')
        page.evaluate('async()=>await queue')
        return page
    def press(p,name):
        p.get_by_role('button',name=name,exact=True).click()
        p.evaluate('async()=>await queue')
    def home(p):
        p.locator('#home').click()
        p.evaluate('async()=>await queue')
    def fits(p):
        assert p.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),p.viewport_size
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=shutil.which('chromium'),headless=True)
            for width in [1366,344]:
                p=open_page(width)
                press(p,'예제 가져오기')
                if width==344:
                    p.locator('#themeToggle').click()
                expect(p.locator('.week-bars button')).to_have_count(7)
                fits(p)
                p.locator('.plan-settings summary').click()
                expect(p.locator('[data-plan="dailySize"]')).to_have_count(0)
                p.evaluate("async()=>await queue")
                p.locator('[data-action="start-daily"]').click()
                p.wait_for_function('active()?.ids.length===3')
                p.evaluate('attention.since -= 200000')
                press(p,'모르는 문제')
                press(p,'정답 확인')
                expect(p.locator('.reflection')).to_be_visible()
                assert 90000<=p.evaluate("active().elapsed['demo-1']")<105000
                press(p,'헷갈려요')
                expect(p.locator('[data-confidence="unsure"]')).to_have_attribute('aria-pressed','true')
                p.get_by_placeholder('이 문항에 메모 남기기').fill('합성 메모 * 복습')
                p.evaluate('async()=>await queue')
                fits(p)
                home(p)
                expect(p.locator('.today-plan h2')).to_contain_text('복습할 문제 1개')
                p.locator('.week-bars button').last.click()
                expect(p.locator('.week-detail')).to_contain_text('오답 1')
                p.locator('[data-action="start-daily"]').click()
                p.wait_for_function('active()?.ids.length===1')
                press(p,'2번')
                press(p,'정답 확인')
                expect(p.locator('.memo')).to_have_value('합성 메모 * 복습')
                p.locator('[data-confidence=guess]').click()
                p.evaluate('async()=>await queue')
                home(p)
                expect(p.locator('.today-plan h2')).not_to_contain_text('복습할 문제 1개')
                p.locator('[data-subset=memo]').check()
                assert p.locator('[data-scope-summary]').first.inner_text().startswith('선택: 1문항')
                p.locator('[data-subset=all]').check()
                press(p,'모의시험 시작')
                expect(p.locator('.reflection,.exp-stage img,.memo')).to_have_count(0)
                press(p,'2번')
                expect(p.locator('.reflection,.exp-stage img,.memo')).to_have_count(0)
                press(p,'문항 선택')
                press(p,'제출하기')
                if width<720:
                    p.get_by_role('button',name='정답·해설',exact=False).click()
                expect(p.locator('.memo')).to_have_value('합성 메모 * 복습')
                fits(p)
                home(p)
                with p.expect_download() as result:
                    press(p,'전체 백업')
                backup_file=result.value.path()
                restored=open_page(width)
                with restored.expect_file_chooser() as chooser:
                    restored.get_by_role('button',name='백업 복원',exact=True).click()
                chooser.value.set_files(str(Path(backup_file)))
                restored.wait_for_function("all('s:').length===3")
                assert restored.evaluate("linkedNote(banks()[0].id,'demo-1').memo")=='합성 메모 * 복습'
                assert restored.evaluate("all('s:').some(s=>s.confidence?.['demo-1']==='guess')")
                assert restored.evaluate("historyFor(banks()[0]).get('demo-1').wrongCount===1")
                assert restored.evaluate("all('s:').some(s=>s.elapsed?.['demo-1']>=90000)")
                p.context.close()
                restored.context.close()
            browser.close()
        assert not errors,errors
        print('PASS spaced review, calendar, activity limit, hidden answers, confidence, memo and backup at 1366 and 344 px')
    finally:
        host.shutdown()
        host.server_close()
        thread.join(5)


if __name__=='__main__':
    run()
