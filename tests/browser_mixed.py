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
    page = browser.new_page(viewport=dict(width=1050, height=1280), has_touch=True)
    page.set_default_timeout(3500)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(f"http://127.0.0.1:{server.server_port}/")
    page.evaluate("async()=>{await queue; await loadZip(await (await fetch('sample.zip')).blob())}")

    def click(label):
        page.get_by_text(label, exact=True).first.click()
        page.evaluate("queue")

    page.evaluate("""()=>{
      const b=banks()[0],q=b.questions[0];
      const names=['전기자기학','전력공학','전기기기','회로이론·제어공학','전기설비기술기준'];
      b.questions=Array.from({length:1500},(_,i)=>({...q,id:'mix-'+i,number:i%100+1,
        year:String(2022+Math.floor(i/300)),round:1+Math.floor(i/100)%3,subject:names[Math.floor(i/20)%5]}));
      questionIndexes.delete(b);scopeSel.initialized=false;home();
    }""")
    box = page.locator('.mixed-rounds')
    expect(box.locator('strong')).to_have_text('15개 회차 · 총 100문항')
    import os
    if os.getenv("MIX_PREVIEW"):
        box.screenshot(path=os.environ["MIX_PREVIEW"])
    page.set_viewport_size(dict(width=360,height=850))
    assert box.evaluate("el=>el.scrollWidth<=el.clientWidth")
    first,last = box.locator('select').all()
    first.select_option('5')
    last.select_option('4')
    expect(box.locator('button').first).to_be_disabled()
    last.select_option('8')
    click("랜덤 학습 시작")
    expect(page.locator('[data-action="toggle-meta"], .study-meta-details')).to_have_count(0)
    ids=page.evaluate("active()?.ids")
    assert ids, page.evaluate("statusEl.textContent")
    for n in range(2):
        source=int(ids[n][4:])
        expect(page.locator(".pane-toolbar span").first).to_have_text(
            f"문항 {n+1} / 100 · {2022+source//300}년 {1+source//100%3}회차")
        if not n:
            click("다음 →")
    assert len(set(ids))==len(ids)==100
    assert all(500<=int(i[4:])<900 for i in ids)
    assert all(int(i[4:])%100//20==n//20 for n,i in enumerate(ids))
    def back():
        page.locator("#home").click()
        page.evaluate("queue")

    click("1번")
    back()
    expect(page.locator(".history-fold[open] button")).to_have_count(1)
    click("학습 시작")
    click("1번")
    page.evaluate("change(s=>s.index=22)")
    click("1번")
    back()
    main=page.locator(".session-list").first.locator("button")
    expect(main).to_have_count(2)
    for subject,position in [("전기자기학",0),("전력공학",22)]:
        main.filter(has_text=subject).click()
        page.evaluate("queue")
        assert page.evaluate("active().index")==position
        back()
    page.evaluate("""()=>{
      const b=banks()[0],due=b.questions.slice(0,86);
      saveSettings({dailySize:5});
      view.replaceChildren(recommendationHeader(b,{today:0,week:[],attempts:0,previous:0,yes:0,unseen:[],due,
        schedule:new Map(due.map(q=>[q.id,{reason:"최근 오답"}]))},picked=>window.picked=picked));
    }""")
    page.locator('[data-action="start-daily"]').click()
    assert page.evaluate('window.picked.length')==86
    assert not errors, errors
    browser.close()
    server.shutdown()
