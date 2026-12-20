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
    click("계산기")
    box=page.locator("#calculator")
    field=box.locator("math-field")
    out=box.locator("output")
    def key(label):
        box.get_by_role('button',name=label,exact=True).click()

    def seq(labels):
        for name in labels.split():
            key(name)
    for label in ["□/□","∫","√","xʸ","logₐ","÷"]:
        expect(box.get_by_role("button",name=label,exact=True).locator("svg")).to_be_visible()
    seq("1 □/□ 2 ▶ + 1 □/□ 3 =")
    expect(out.locator(".calc-ratio span")).to_have_text(["5","6"])
    key("S⇔D")
    expect(out).to_have_text("0.833333333333")
    key("S⇔D")
    seq("AC 5 SHIFT (−) 9 0 =")
    expect(out).to_have_text("5i")
    seq("AC 3 + 4 ALPHA ENG =")
    expect(out).to_have_text("3 + 4i")
    key("MODE")
    key("r∠θ · 극좌표")
    expect(out).to_contain_text("5 ∠ 53.1301")
    key("MODE")
    key("a+bi · 직교형")
    seq("AC 1 ÷ 0 =")
    expect(out).to_contain_text("0으로")
    key("MODE")
    key("RAD · 라디안")
    seq("AC ∫ □/□ SHIFT ×10ˣ ▼ 3 ▶ ▶ 0 ▶ sin ALPHA ) ) =")
    expect(out.locator(".calc-ratio span")).to_have_text(["1","2"])
    key("계산 기록")
    box.locator(".calc-log button").first.click()
    seq("× 2 =")
    expect(out).to_have_text("1")
    seq("AC 2 x² + √ 9 ▶ =")
    expect(out).to_have_text("7")
    seq("AC 4 7 0 0 = ENG")
    expect(out).to_have_text("4.7×10^3")
    seq("AC")
    field.click()
    page.keyboard.type("123")
    page.keyboard.press("Enter")
    expect(out).to_have_text("123")
    assert page.evaluate("!Object.keys(active().answers).length")
    def drag(selector,dx,dy):
        rect=box.locator(selector).bounding_box()
        page.mouse.move(rect["x"]+10,rect["y"]+10)
        page.mouse.down()
        page.mouse.move(rect["x"]+10+dx,rect["y"]+10+dy)
        page.mouse.up()
    before=box.bounding_box()
    drag(".calc-head strong",-120,10)
    assert box.bounding_box()["x"]==before["x"]-120
    drag(".calc-foot span",45,30)
    assert abs(box.bounding_box()["width"]-before["width"]-45)<0.1
    page.set_viewport_size(dict(width=360,height=760))
    page.wait_for_timeout(350)
    expect(box).to_be_in_viewport(ratio=0.99)
    assert box.bounding_box()["width"] <= 217
    drag(".calc-foot span",-80,-100)
    page.wait_for_timeout(200)
    rect=box.bounding_box()
    display=box.locator(".calc-display").bounding_box()
    for control in box.locator(".calc-head > *").all():
        bounds=control.bounding_box()
        assert rect["y"] <= bounds["y"] and bounds["y"]+bounds["height"] <= display["y"]
    assert abs(rect["width"]-176)<0.1 and abs(rect["height"]-280)<0.1
    assert box.locator(".calc-pad").evaluate("p=>p.scrollHeight<=p.clientHeight+1")
    seq("AC ENG")
    field.evaluate("(f,s)=>f.value=s",r"\sqrt{3}\times200\times10\sqrt{3}\times\sqrt{1-0.8^2}")
    key("=")
    expect(out).to_have_text("3600")
    expect(box.locator("select")).to_have_count(0)
    key("계산기 접기")
    expect(field).to_be_hidden()
    key("계산기 펼치기")
    expect(out).to_have_text("3600")
    for width in (360,960,360):
        page.set_viewport_size(dict(width=width,height=760))
        page.wait_for_timeout(250)
        assert field.evaluate("""f=>{
            const c=f.shadowRoot.querySelector('[part="content"]');
            return c.clientWidth>0 && c.scrollWidth<=c.clientWidth;
        }""")
    key("계산기 닫기")
    expect(box).to_be_hidden()
    expect(page.locator('[data-action=calculator]')).to_be_in_viewport()
    click("계산기")
    page.keyboard.press("Escape")
    expect(box).to_be_hidden()
    expect(page.locator(".pane-answer-bar")).to_be_in_viewport()
    page.evaluate("navigator.serviceWorker.ready.then(()=>true)")
    page.context.set_offline(True)
    page.reload()
    page.evaluate("queue")
    click("계산기")
    seq("1 □/□ 2 =")
    expect(out.locator(".calc-ratio span")).to_have_text(["1","2"])
    assert page.evaluate("document.fonts.check('18px KaTeX_Main')")
    assert not errors, errors
    browser.close()
    server.shutdown()
