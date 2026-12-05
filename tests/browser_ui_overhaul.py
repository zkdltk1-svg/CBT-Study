"""Verify the redesigned study options and revealed answers in isolated Chrome."""

import re
import threading
from functools import partial
from http.server import ThreadingHTTPServer

from playwright.sync_api import expect, sync_playwright

from browser_filter_cascade import APP, QuietHandler


def verify_theme(page):
    toggle = page.locator("#themeToggle")
    root = page.locator("html")
    color = page.locator('meta[name="theme-color"]')
    for theme, label, pressed, theme_color in (
        ("light", "다크", "false", "#0f4c3a"),
        ("dark", "라이트", "true", "#0d1714"),
    ):
        expect(root).to_have_attribute("data-theme", theme)
        expect(toggle).to_have_text(label)
        expect(toggle).to_have_attribute("aria-pressed", pressed)
        expect(color).to_have_attribute("content", theme_color)
        if theme == "light":
            toggle.click()
    page.reload()
    expect(root).to_have_attribute("data-theme", "dark")
    expect(toggle).to_have_attribute("aria-pressed", "true")
    toggle.click()
    expect(root).to_have_attribute("data-theme", "light")


def verify_study(page):
    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def subset(value):
        return page.locator(f'[data-subset="{value}"]')

    def option(value):
        return page.locator(f'.pane-answer-bar [data-option="{value}"]')

    page.once("dialog", lambda dialog: dialog.accept())
    button("예제 가져오기").click()
    tree = page.locator(".taxonomy-tree")
    expect(tree).to_be_visible()
    expect(tree.locator("[data-tax-year]")).not_to_have_count(0)
    expect(tree.locator("[data-tax-round]")).not_to_have_count(0)
    panel = page.locator("section").filter(has=page.locator(".study-options")).last
    expect(panel.locator("select, input[type=search], input[type=number]")).to_have_count(0)
    for label in ("연도", "회차", "과목", "검색", "시험 기준", "최대 문항 수", "시험 시간(분)"):
        expect(panel.get_by_label(label, exact=True)).to_have_count(0)
    expect(panel.locator(".option-group")).to_have_count(3)

    summary = tree.locator("[data-scope-summary]")
    tree.locator('[data-action="clear-all-scopes"]').click()
    expect(summary).to_contain_text("선택: 0문항")
    tree.locator('[data-action="select-all-scopes"]').click()
    expect(summary).to_contain_text("선택: 3문항")

    ordered = page.locator('[data-order="ordered"]')
    random = page.locator('[data-order="random"]')
    errors = page.locator('[data-order="errors"]')
    expect(ordered).to_be_checked()
    random.check()
    expect(ordered).not_to_be_checked()
    errors.check()
    expect(random).not_to_be_checked()
    expect(page.locator("[data-order]:checked")).to_have_count(1)
    ordered.check()

    instant = page.locator('[data-instant="1"]')
    expect(instant).not_to_be_checked()
    button("모의시험 시작").click()
    page.wait_for_function("active()?.mode === 'exam'")
    assert page.evaluate("active().ids") == ["demo-1", "demo-2"]
    assert page.evaluate("active().deadline - Date.now() > 590000 && active().deadline - Date.now() <= 600000 && active().rule === null")
    option(1).click()
    page.wait_for_function("active()?.answers['demo-1'] === 1")
    expect(page.locator(".exp-box, .answer-correct, .answer-wrong")).to_have_count(0)
    bookmark = page.locator('[data-action="toggle-bookmark"]')
    bookmark.click()
    expect(bookmark).to_have_text("★ 북마크")
    button("문항 선택").click()
    page.once("dialog", lambda dialog: dialog.accept())
    button("제출하기").click()
    explanation = page.locator(".exp-box.res-bad")
    expect(explanation).to_be_visible()
    expect(explanation.locator("h2, .exp-summary-row")).to_have_count(0)
    for label in ("내 답안", "정답", "출처 PDF"):
        expect(explanation).not_to_contain_text(label)
    expect(explanation.locator(".exp-toolbar .pane-zoom")).to_be_visible()
    expect(explanation.locator(".exp-stage img[alt='원문 해설']")).to_be_visible()
    expect(option(1)).to_have_class(re.compile(r"\banswer-wrong\b"))
    expect(option(2)).to_have_class(re.compile(r"\banswer-correct\b"))

    page.locator("#home").click()
    expect(subset("all")).to_be_checked()
    subset("wrong").check()
    expect(subset("all")).not_to_be_checked()
    expect(summary).to_contain_text("선택: 1문항")
    subset("mark").check()
    expect(summary).to_contain_text("선택: 1문항")
    subset("blank").check()
    expect(summary).to_contain_text("선택: 2문항")
    button("학습 시작").click()
    page.wait_for_function("active()?.mode === 'study'")
    assert page.evaluate("active().ids") == ["demo-1", "demo-2"]
    assert not page.evaluate("active().instant")
    expect(button("정답 확인")).to_be_visible()

    page.locator("#home").click()
    subset("wrong").check()
    subset("wrong").uncheck()
    expect(subset("all")).to_be_checked()
    subset("wrong").check()
    subset("mark").check()
    subset("all").check()
    expect(page.locator("[data-subset]:checked")).to_have_count(1)
    expect(summary).to_contain_text("선택: 3문항")
    instant.check()
    button("학습 시작").click()
    page.wait_for_function("active()?.mode === 'study' && active().instant")
    expect(button("정답 확인")).to_have_count(0)
    option(2).click()
    expect(page.locator(".exp-box.res-ok")).to_be_visible()
    page.locator("#home").click()
    expect(instant).to_be_checked()
    instant.uncheck()
    button("학습 시작").click()
    page.wait_for_function("active()?.mode === 'study' && !active().instant")
    expect(button("정답 확인")).to_be_visible()


def main():
    handler = partial(QuietHandler, directory=str(APP))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="chrome", headless=True)
                with browser.new_context(viewport={"width": 1440, "height": 1000}) as context:
                    page = context.new_page()
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    verify_theme(page)
                    verify_study(page)
                    assert not errors, errors
                browser.close()
        finally:
            server.shutdown()
            thread.join()
    print("PASS isolated Chrome study UI overhaul.")


if __name__ == "__main__":
    main()
