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
    ratio = 0.5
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
        click("필기창 ON")
        expect(paper).to_have_count(0)
        expect(exp).to_be_visible()
        a, b = q.bounding_box(), solution.bounding_box()
        assert abs(a["y"]-b["y"]) < 2 and abs(b["x"]-7-width*ratio) < 3
        handle = page.locator(".reading-only .split-resizer").bounding_box()
        page.mouse.move(handle["x"]+7,handle["y"]+70)
        page.mouse.down()
        ratio = 0.62 if ratio < 0.5 else 0.38
        page.mouse.move(width*ratio,handle["y"]+70)
        page.mouse.up()
        assert abs(solution.bounding_box()["x"]-7-width*ratio) < 3
        click("필기창 OFF")
        expect(paper.locator("polyline")).to_have_count(1)
    click("다음 →")
    expect(exp).to_be_visible()
    expect(paper.locator("polyline")).to_have_count(0)
    click("화면분할 ON")
    expect(page.locator(".question-pane .inline-explanation img").first).to_be_visible()
    expect(page.locator(".pane-tabs")).to_have_count(0)
    page.evaluate("saveSettings({imageZoom:40,expZoom:40})")
    page.set_viewport_size(dict(width=500, height=800))
    page.wait_for_timeout(300)
    expect(controls).to_have_count(0)
    expect(page.locator(".pane-tabs, .split-right")).to_have_count(0)
    expect(page.locator(".question-pane .inline-explanation strong").first).to_have_text("해설")
    question = page.locator(".question-stage img").first.bounding_box()
    assert exp.bounding_box()["y"] >= question["y"] + question["height"]
    expect(exp).to_be_visible()
    click("화면분할 OFF")
    expect(paper).to_be_visible()
    click("화면분할 ON")
    expect(page.locator(".inline-explanation")).to_be_visible()
    page.set_viewport_size(dict(width=960, height=1280))
    page.wait_for_timeout(300)
    click("화면분할 OFF")
    click("다음 →")
    expect(controls).to_have_count(0)
    expect(exp).to_be_visible()
    # Simulate asynchronously loaded scans matching the iPad example.
    page.set_viewport_size(dict(width=1280, height=830))
    page.wait_for_timeout(300)
    page.evaluate("""() => {
        setImageSource = (im,bank,name) => {
          const canvas=document.createElement('canvas');
          canvas.width=1000;
          canvas.height=name.includes('-0.png')?590:715;
          setTimeout(()=>im.src=canvas.toDataURL(),60);
        };
        saveSettings({imageZoom:55,expZoom:55});
        show();
    }""")
    expect(exp).to_be_visible()
    assert abs(exp.bounding_box()["x"]-page.locator('.exp-stage').bounding_box()["x"])<1
    click("설정")
    fit = page.get_by_text("자동맞춤",exact=True)
    fit.first.click()
    fit.last.click()
    page.locator("#studySettings").get_by_text("닫기",exact=True).click()

    def check_fit():
        for selector in [".question-stage", ".exp-stage"]:
            stage = page.locator(selector)
            expect(stage.locator("img").first).to_be_visible()
            page.wait_for_function("""sel=>{
              const el=document.querySelector(sel), im=el.querySelector('img');
              return im.naturalWidth && im.style.width.endsWith('px');
            }""", arg=selector)
            metrics=stage.evaluate("""el=>{
              const img=el.querySelector('img'), r=img.getBoundingClientRect();
              const pane=el.closest('.pane-scroll').getBoundingClientRect();
              const rect=el.getBoundingClientRect();
              return [r.left-rect.left,r.top-rect.top,rect.width-r.width,pane.bottom-r.bottom,
                      r.height-r.width*img.naturalHeight/img.naturalWidth];
            }""")
            x,y,right,bottom,distortion=metrics
            assert abs(x)<1 and abs(y)<1 and abs(distortion)<1, metrics
            assert right>=-1 and bottom>=0 and (right<2 or bottom<11), metrics

    check_fit()
    handle = page.locator('.split-resizer').bounding_box()
    page.mouse.move(handle["x"]+5,handle["y"]+30)
    page.mouse.down()
    page.mouse.move(120,handle["y"]+30)
    page.mouse.up()
    page.wait_for_timeout(150)
    assert page.evaluate("uiSettings.stackedReadingWidth") == 30
    assert abs(paper.bounding_box()["width"] - (1280*.70-10)) < 2
    check_fit()
    page.set_viewport_size(dict(width=960,height=1280))
    page.wait_for_timeout(350)
    check_fit()
    page.locator('[data-zoom="question-out"]').click()
    page.evaluate("queue")
    assert page.evaluate("uiSettings.imageZoom!== 'auto' && uiSettings.expZoom==='auto'")
    page.evaluate("home()")
    expect(together).to_be_checked()
    click("모의시험 시작")
    expect(page.locator(".pane-answer-bar")).to_be_visible()
    expect(page.locator(".study-pair, .exp-stage")).to_have_count(0)
    assert not errors, errors
    browser.close()
    server.shutdown()
