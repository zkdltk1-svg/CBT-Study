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

    quick = page.locator('input[data-quick]')
    together = page.locator('input[data-together]')
    quick.check()
    together.check()
    expect(quick).not_to_be_checked()
    click("학습 시작")
    paper = page.locator(".scratch-paper")
    exp = page.locator(".exp-stage img").first
    expect(exp).to_be_visible()
    expect(paper).to_be_visible()
    assert page.evaluate("!Object.keys(active().results).length")
    q = page.locator(".split-left")
    solution = page.locator(".study-pair .split-right")
    assert solution.bounding_box()["x"] > 400
    assert paper.bounding_box()["y"] > solution.bounding_box()["y"] + 300
    box = paper.bounding_box()
    page.mouse.click(box["x"]+50, box["y"]+50)
    controls = page.locator(".pane-answer-bar, .quick-submit, .self-grade-row")
    expect(controls).to_have_count(0)
    page.keyboard.press("1")
    page.evaluate("queue")
    assert page.evaluate("!Object.keys(active().answers).length")
    expect(paper.locator("polyline")).to_have_count(1)
    expect(exp).to_be_visible()
    for width, height in [(1280, 830), (1280, 960), (1024, 768), (960, 1280)]:
        page.set_viewport_size(dict(width=width, height=height))
        page.wait_for_timeout(300)
        expect(controls).to_have_count(0)
        a, b, c = [el.bounding_box() for el in (q, solution, paper)]
        if width > height:
            assert abs(a["x"]-b["x"]) < 1
            assert abs(a["y"]+a["height"]-b["y"]) < 1
            assert abs(a["height"]-b["height"]) < 1
            assert abs(a["width"]-width*.67) < 2
            assert c["x"] >= b["x"]+b["width"]-1
            assert c["height"] > a["height"]*1.6
            assert abs(c["y"]+c["height"]-b["y"]-b["height"]) < 2
        else:
            assert a["x"] < b["x"] and abs(a["y"]-b["y"]) < 2
            assert c["width"] > width*.9 and c["y"] >= b["y"]+b["height"]
        expect(paper.locator("polyline")).to_have_count(1)
    click("다음 →")
    expect(exp).to_be_visible()
    expect(paper.locator("polyline")).to_have_count(0)
    page.set_viewport_size(dict(width=500, height=800))
    page.wait_for_timeout(300)
    expect(controls).to_have_count(0)
    click("정답·해설")
    expect(exp).to_be_visible()
    page.set_viewport_size(dict(width=960, height=1280))
    page.wait_for_timeout(300)
    click("다음 →")
    expect(controls).to_have_count(0)
    expect(exp).to_be_visible()
    page.evaluate("home()")
    expect(together).to_be_checked()
    click("모의시험 시작")
    expect(page.locator(".pane-answer-bar")).to_be_visible()
    expect(page.locator(".study-pair, .exp-stage")).to_have_count(0)
    assert not errors, errors
    browser.close()
    server.shutdown()
