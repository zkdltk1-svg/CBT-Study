"""Exercise version-preserving and records-only restore in fresh, disposable Chrome contexts."""
import argparse
from pathlib import Path
import threading
from playwright.sync_api import sync_playwright
from browser_bank_delete import QuietHandler, ThreadingHTTPServer


def run(delivery):
    server=ThreadingHTTPServer(("127.0.0.1",0),QuietHandler)
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    written=next(delivery.glob("소방*1680.zip"))
    single=next(delivery.glob("*/2021-round4-80.zip"))
    errors=[]

    def fresh():
        ctx=browser.new_context()
        page=ctx.new_page()
        page.set_default_timeout(20000)
        page.on("dialog",lambda d:d.accept())
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        page.evaluate("async()=>await queue")
        return page

    def click(p,label):
        p.get_by_role("button",name=label,exact=True).click()
        p.evaluate("async()=>await queue")

    def upload(p,path,operation="loadZip"):
        p.evaluate("""()=>{const f=document.createElement("input");f.type="file";f.id="importTest";document.body.append(f)}""")
        p.locator("#importTest").set_input_files(str(path.resolve()))
        p.evaluate("""async op=>{const f=document.querySelector("#importTest");try{await window[op](f.files[0])}finally{f.remove()}}""",operation)

    def export(p,label):
        with p.expect_download() as download:
            click(p,label)
        return download.value.path()

    def check(p,bank_count):
        p.reload()
        p.evaluate("async()=>await queue")
        assert p.evaluate("""()=>[banks().length,all('b:').length,all('s:').length,
           findOrphanedSessions(records).length,document.querySelectorAll('.session-list button').length]""")==[1,bank_count,1,0,1]
        assert p.evaluate("""()=>{const b=banks()[0],q=b.questions.find(q=>normalizeYear(q.year)==='2021'&&
          normalizeRound(q.round).key==='4회'&&q.number===66);
          return [historyFor(b).get(q.id)?.latest,linkedNote(b.id,q.id).mark,linkedNote(b.id,q.id).flag]}""")==["오답",True,True]
        p.locator(".session-list button").first.click()
        p.evaluate("async()=>await queue")
        assert p.evaluate("active().index===65 && active().answers[active().ids[65]]==='__unknown__'")
        assert p.locator("[data-action=toggle-bookmark]").inner_text()=="★ 북마크"
        p.locator("#home").click()
        p.evaluate("async()=>await queue")

    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel="chrome",headless=True)
            source=fresh()
            upload(source,single)
            click(source,"학습 시작")
            source.evaluate("async()=>await change(s=>s.index=65)")
            source.locator("[data-action=toggle-bookmark]").click()
            source.evaluate("async()=>await queue")
            click(source,"모르는 문제")
            if source.get_by_role("button",name="정답 확인",exact=True).count():
                click(source,"정답 확인")
            source.locator("#home").click()
            source.evaluate("async()=>await queue")
            full=export(source,"전체 백업")
            records_only=export(source,"학습 기록 백업")
            original=source.evaluate("all('s:')[0].snapshot")
            check(source,1)
            for backup,expected in [(full,2),(records_only,1)]:
                dest=fresh()
                upload(dest,written)
                upload(dest,backup,"restore")
                check(dest,expected)
                upload(dest,backup,"restore")
                check(dest,expected)
                if expected==2:
                    assert dest.evaluate("all('s:')[0].snapshot")==original
                else:
                    assert dest.evaluate("all('s:')[0].restoredFrom.ids") == list(original)
                dest.context.close()
            empty=fresh()
            upload(empty,full,"restore")
            check(empty,1)
            upload(empty,written)
            check(empty,2)
            empty.context.close()
            click(source,"모의시험 시작")
            assert source.evaluate("active().rule?.id")=="fire-electric-written"
            source.evaluate("async()=>await finish(false)")
            source.locator("#home").click()
            source.evaluate("async()=>await queue")
            assert "1 / 80" in source.locator(".hero-stats").inner_text()
            source.context.close()
            separate=fresh()
            upload(separate,written)
            upload(separate,single)
            assert separate.evaluate("all('b:').length")==1
            separate.context.close()
            blank=fresh()
            upload(blank,next(delivery.glob("*/2019-round1-80.zip")))
            click(blank,"모의시험 시작")
            assert blank.evaluate("active().ids.length") == 80
            click(blank,"문항 선택")
            click(blank,"제출하기")
            assert blank.evaluate("Object.values(active().results).filter(r=>r==='미응답').length") == 80
            blank.locator("#home").click()
            blank.evaluate("async()=>await queue")
            blank.reload()
            blank.evaluate("async()=>await queue")
            assert "0 / 80 (0%)" in blank.locator(".hero-stats").inner_text()
            blank.locator("[data-subset='blank']").check()
            assert blank.locator("[data-scope-summary]").first.inner_text().startswith("선택: 80문항")
            blank.context.close()
            browser.close()
        assert not errors,errors
        print("PASS actual 2021 round 4, full and records-only imports twice, reverse order, aliases, snapshot, progress, blank 80/80 submission and exam rule")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("delivery",type=Path)
    run(parser.parse_args().delivery)
