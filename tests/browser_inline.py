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
    page = browser.new_page(viewport=dict(width=549, height=940), has_touch=True)
    page.set_default_timeout(3500)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(f"http://127.0.0.1:{server.server_port}/")
    page.evaluate("async()=>{await queue; await loadZip(await (await fetch('sample.zip')).blob())}")

    def click(label):
        page.get_by_text(label, exact=True).first.click()
        page.evaluate("queue")

    below = page.locator('input[data-below]')
    page.locator('input[data-together]').check()
    below.check()
    expect(page.locator('input[data-together]')).not_to_be_checked()
    page.locator('input[data-instant]').check()
    page.evaluate("saveSettings({imageZoom:'auto',expZoom:'auto',autoNext:true})")
    click("학습 시작")
    hidden = page.locator(".pane-tabs, .exp-stage, .exp-placeholder, .inline-explanation, .split-right")
    expect(hidden).to_have_count(0)
    question = page.locator(".question-stage img").first
    expect(question).to_be_visible()
    page.wait_for_timeout(250)
    before = question.bounding_box()
    click("1번")
    explanation = page.locator(".inline-explanation .exp-stage img").first
    expect(explanation).to_be_visible()
    page.wait_for_timeout(450)
    assert question.bounding_box() == before, (before, question.bounding_box())
    assert explanation.bounding_box()["y"] >= before["y"] + before["height"]
    expect(page.locator(".pane-answer-bar")).to_be_in_viewport()
    click("다음 →")
    expect(hidden).to_have_count(0)
    click("설정")
    click("선택 즉시 채점")
    page.locator("#studySettings").get_by_text("닫기", exact=True).click()
    click("1번")
    expect(hidden).to_have_count(0)
    click("정답 확인")
    expect(explanation).to_be_visible()
    click("화면분할 OFF")
    expect(page.locator(".split-workspace.is-split .explanation-pane")).to_be_visible()
    click("설정")
    click("채점 후 문제 아래에 해설 표시")
    expect(explanation).to_be_visible()
    page.evaluate("home()")
    expect(below).to_be_checked()
    click("모의시험 시작")
    click("1번")
    expect(page.locator(".inline-explanation, .exp-stage")).to_have_count(0)
    assert not errors, errors
    browser.close()
    server.shutdown()
