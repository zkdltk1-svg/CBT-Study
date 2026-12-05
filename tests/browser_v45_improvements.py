"""Exercise V4.5 study controls in headless Chrome with a disposable context."""

import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def verify_study(page):
    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def click_while_scrolled(control):
        # DOM click preserves the precondition without Playwright scrolling the
        # control into view before firing the click.
        control.evaluate("""button => {
            window.scrollTo(0, 500);
            if (window.scrollY !== 500) throw Error('Expected a scrolled document');
            button.click();
        }""")

    def start_study():
        button("학습 시작").click()
        expect(button("2번")).to_be_visible()

    page.once("dialog", lambda dialog: dialog.accept())
    button("예제 가져오기").click()
    instant = page.locator('[data-instant="1"]')
    expect(page.get_by_role("checkbox", name="선택 즉시 정답 확인")).not_to_be_checked()

    # Keep both screens tall enough that replacing #view cannot clamp scrollY
    # to zero. Disable anchoring so layout changes cannot fake a reset.
    page.add_style_tag(content="html { overflow-anchor: none; } body { min-height: 1600px; }")
    click_while_scrolled(button("학습 시작"))
    expect(button("2번")).to_be_visible()
    assert page.evaluate("window.scrollY") == 0

    explanation = page.locator(".exp-box")
    button("2번").click()
    page.evaluate("() => queue")
    assert page.evaluate("active().answers['demo-1']") == 2
    assert page.evaluate("active().results['demo-1'] === undefined")
    expect(explanation).to_have_count(0)
    button("정답 확인").click()
    expect(page.locator(".exp-box.res-ok")).to_be_visible()
    expect(page.get_by_alt_text("원문 해설", exact=True)).to_be_visible()

    click_while_scrolled(button("다음 →"))
    page.wait_for_function("active()?.index === 1")
    assert page.evaluate("window.scrollY") == 0

    page.locator("#home").click()
    instant.check()
    start_study()
    assert page.evaluate("active().instant === true")
    expect(explanation).to_have_count(0)
    button("2번").click()
    expect(page.locator(".exp-box.res-ok")).to_be_visible()
    expect(page.get_by_alt_text("원문 해설", exact=True)).to_be_visible()
    assert page.evaluate("active().results['demo-1']") == "정답"

    page.locator("#home").click()
    instant.uncheck()
    start_study()
    page.evaluate("""() => {
        const buttons = [...document.querySelectorAll('#view button')];
        buttons.find(b => b.textContent === '4번').click();
        buttons.find(b => b.textContent === '정답 확인').click();
        return queue;
    }""")
    assert "답을 먼저 선택하세요." not in page.locator("#status").text_content()
    expect(page.locator(".exp-box.res-bad")).to_be_visible()
    assert page.evaluate("active().results['demo-1']") == "오답"


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def main():
    handler = partial(QuietHandler, directory=str(ROOT / "app"))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="chrome", headless=True)
                try:
                    context = browser.new_context(viewport={"width": 680, "height": 800})
                    try:
                        page = context.new_page()
                        errors = []
                        page.on("pageerror", lambda error: errors.append(str(error)))
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        verify_study(page)
                        assert not errors, errors
                    finally:
                        context.close()
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()
    print("PASS isolated Chrome study grading, scroll resets, and rapid confirmation.")


if __name__ == "__main__":
    main()
