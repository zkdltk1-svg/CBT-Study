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
    field=box.locator("input")
    out=box.locator("output")
    def key(label):
        box.get_by_role('button',name=label,exact=True).click()

    for label in ['sin','3','0',')','+','1','a/b','2','=']:
        key(label)
    expect(out).to_have_text("1")
    field.fill("1/3 + 1/6")
    field.press("Enter")
    key("분수")
    expect(out).to_have_text("1/2")
    key("분수")
    expect(out).to_have_text("0.5")
    field.fill("4700")
    field.press("Enter")
    key("ENG")
    expect(out).to_have_text("4.7×10^3")
    key("ENG")
    for formula,result in [('2^3^2','512'),('-2^2','-4'),('1/0','0으로 나눌 수 없습니다.'),
                           ('√(−1)','1i'),('log(100)+ln(e)','3'),('asin(0.5)','30'),('cos(90)','0'),('sin(180)','0'),
                           ('(3+4i)×(3−4i)','25'),('5∠90','5i'),('3+4i','3 + 4i')]:
        field.fill(formula)
        field.press("Enter")
        expect(out).to_have_text(result)
    key("a+bi")
    expect(out).to_contain_text("5 ∠ 53.1301")
    key("r∠θ")
    key("DEG")
    field.fill("cos(π)")
    field.press("Enter")
    expect(out).to_have_text("-1")
    key("기록")
    box.locator(".calc-log button").nth(1).click()
    expect(out).to_have_text("3 + 4i")
    key("×")
    key("2")
    key("=")
    expect(out).to_have_text("6 + 8i")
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
    assert box.bounding_box()["width"]==before["width"]+45
    page.set_viewport_size(dict(width=360,height=760))
    page.wait_for_timeout(350)
    expect(box).to_be_in_viewport(ratio=0.99)
    key("계산기 닫기")
    expect(box).to_be_hidden()
    expect(page.locator('[data-action=calculator]')).to_be_in_viewport()
    click("계산기")
    page.keyboard.press("Escape")
    expect(box).to_be_hidden()
    expect(page.locator(".pane-answer-bar")).to_be_in_viewport()
    assert not errors, errors
    browser.close()
    server.shutdown()
