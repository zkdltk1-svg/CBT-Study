from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright, expect
import shutil

app = Path(__file__).resolve().parents[1] / "app"
handler = partial(SimpleHTTPRequestHandler, directory=str(app))
with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as pw:
    Thread(target=server.serve_forever, daemon=True).start()
    browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
    page = browser.new_page(viewport=dict(width=960, height=1280), has_touch=True)
    page.set_default_timeout(3500)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(f"http://127.0.0.1:{server.server_port}/")
    page.evaluate("async()=>{await queue; await loadZip(await (await fetch('sample.zip')).blob())}")

    def click(label):
        page.get_by_text(label, exact=True).first.click()
        page.evaluate("queue")

    click("학습 시작")
    page.evaluate("""()=>{
      const session=active();
      records.get(session.bank).title='전기기사 필기 7개년 전권 (2020~2026) 기출문제 및 상세 해설';
      for(let i=1;i<20;i++){
        const copy={...session,id:crypto.randomUUID(),updated:session.updated-i*1000};
        records.set(sessionKey(copy),copy);
      }
      home();
    }""")
    expect(page.locator('[data-action="resume-latest"]')).to_have_count(0)
    page.locator(".history-fold summary").click()
    rows=page.locator(".history-fold .session-list button")
    expect(rows).to_have_count(20)
    for width in (360,549,960,1280):
        page.set_viewport_size(dict(width=width,height=850))
        expect(page.locator(".history-fold .session-list")).to_have_css("display","block")
        assert rows.evaluate_all("""items=>items.slice(1).every((item,i)=>
          item.getBoundingClientRect().top>=items[i].getBoundingClientRect().bottom+6)""")
        assert rows.evaluate_all("""items=>items.every(item=>{
          const detail=item.querySelector('small').getBoundingClientRect();
          return detail.bottom<=item.getBoundingClientRect().bottom &&
            item.scrollWidth<=item.clientWidth+1;
        })"""), width
        rows.last.scroll_into_view_if_needed()
        expect(rows.last.locator("small").last).to_be_in_viewport()
    def back():
        page.locator("#home").click()
        page.evaluate("queue")

    main=page.locator(".session-list").first.locator("button")
    for _ in range(2):
        click("학습 시작")
        click("1번")
        click("정답 확인")
        click("다음 →")
        back()
    expect(main).to_have_count(1)
    expect(main).to_contain_text("누적 1 / 3 풀이")
    expect(page.get_by_text("과거 학습 기록",exact=False)).to_be_visible()
    main.click()
    page.evaluate("queue")
    assert page.evaluate("active().index")==1
    back()
    page.locator("input[data-together]").check()
    click("학습 시작")
    back()
    expect(main).to_contain_text("해설 읽기")
    page.locator("input[data-together]").uncheck()
    main.click()
    page.evaluate("queue")
    expect(page.locator(".exp-stage img").first).to_be_visible()
    back()
    click("모의시험 시작")
    back()
    expect(page.locator(".history-fold[open] button")).to_have_count(1)
    assert not errors, errors
    browser.close()
    server.shutdown()
