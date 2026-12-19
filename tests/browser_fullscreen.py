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

    toggle=page.locator("#fullscreenToggle")
    toggle.click()
    expect(toggle).to_have_attribute("aria-pressed","true")
    click("학습 시작")
    assert page.evaluate("document.fullscreenElement===document.documentElement")
    expect(page.locator('[data-action="toggle-split"]')).to_be_visible()
    expect(page.locator('[data-action="toggle-meta"]')).to_have_count(0)
    toggle.click()
    expect(toggle).to_have_attribute("aria-pressed","false")
    assert not page.evaluate("document.fullscreenElement")
    toggle.click()
    expect(toggle).to_have_attribute("aria-pressed","true")
    page.evaluate("document.exitFullscreen()")
    expect(toggle).to_have_attribute("aria-pressed","false")
    page.set_viewport_size(dict(width=344,height=800))
    expect(toggle).to_be_in_viewport()
    expect(page.locator('[data-action="toggle-split"]')).to_be_in_viewport()
    assert not errors, errors
    browser.close()
    server.shutdown()
