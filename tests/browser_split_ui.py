"""Check split study panes in disposable headless Chrome contexts."""

import argparse
import json
import math
import threading
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from browser_study_ui_opt import (
    ROOT,
    SELECTED,
    SETTINGS_KEY,
    VIEWPORTS,
    QuietHandler,
    assert_no_overflow,
    current_index,
    omr_opener,
)

SPLIT = ".split-workspace.is-split"
QUESTION_IMAGE = ".split-left img.question"
EXPLANATION_IMAGE = ".split-right .exp-box img"
MEMO = "Split UI regression memo"


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def tab(page, name):
    return page.locator(f'.pane-tabs [data-tab="{name}"]')


def verify_layout(page, split):
    workspace = page.locator(SPLIT)
    tabs = page.locator(".pane-tabs")
    width = page.viewport_size["width"]
    height = page.viewport_size["height"]
    if split:
        expect(workspace).to_be_visible()
        expect(tabs).to_be_hidden()
        left = workspace.locator(".split-left")
        right = workspace.locator(".split-right")
        expect(left).to_be_in_viewport(ratio=0.99)
        expect(right).to_be_in_viewport(ratio=0.99)
        left_box = left.bounding_box()
        right_box = right.bounding_box()
        assert left_box["x"] + left_box["width"] <= right_box["x"] + 1
        assert abs(left_box["y"] - right_box["y"]) <= 1
    else:
        expect(workspace).to_have_count(0)
        expect(tab(page, "question")).to_be_visible()
        expect(tab(page, "explanation")).to_be_visible()

    scroll_width = assert_no_overflow(page, width)
    scroll_height = page.evaluate(
        "() => Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)"
    )
    if split:
        assert scroll_height <= height, f"Page scroll height {scroll_height}px exceeds {height}px"
    return {"split": split, "scroll_width": scroll_width, "scroll_height": scroll_height}


def loaded_image(page, selector):
    image = page.locator(selector).first
    expect(image).to_be_visible()
    page.wait_for_function(
        "selector => document.querySelector(selector)?.naturalWidth > 0", arg=selector
    )
    return image


def grade_question(page, split):
    if not split:
        # The explanation tab may be disabled until the answer is graded.
        explanation_tab = tab(page, "explanation")
        if explanation_tab.is_enabled():
            explanation_tab.click()
            expect(page.locator(".exp-placeholder")).to_be_visible()
            tab(page, "question").click()
    else:
        expect(page.locator(".split-right .exp-placeholder")).to_be_visible()

    explanation = page.locator(".exp-box")
    expect(explanation).to_have_count(0)
    answer = page.locator('[data-option="2"]')
    answer.click()
    expect(answer).to_have_class(SELECTED)
    expect(explanation).to_have_count(0)
    button(page, "정답 확인").click()
    expect(answer).to_be_disabled()
    if split:
        expect(page.locator(".split-right .exp-box")).to_be_visible()
        question = loaded_image(page, QUESTION_IMAGE)
        image = loaded_image(page, EXPLANATION_IMAGE)
        expect(question).to_be_in_viewport()
        expect(image).to_be_in_viewport()
    else:
        tab(page, "explanation").click()
        expect(explanation).to_be_visible()
        loaded_image(page, ".exp-box img")


def verify_zoom(page):
    def widths():
        return [loaded_image(page, selector).bounding_box()["width"]
                for selector in (QUESTION_IMAGE, EXPLANATION_IMAGE)]

    initial = widths()
    page.locator('[data-zoom="question-in"]').click()
    question_zoomed = widths()
    assert question_zoomed[0] > initial[0], (initial, question_zoomed)
    assert math.isclose(question_zoomed[1], initial[1], abs_tol=1), (initial, question_zoomed)
    page.locator('[data-zoom="exp-in"]').click()
    both_zoomed = widths()
    assert both_zoomed[1] > question_zoomed[1], (question_zoomed, both_zoomed)
    assert math.isclose(both_zoomed[0], question_zoomed[0], abs_tol=1), (question_zoomed, both_zoomed)
    return {"initial": initial, "question_zoomed": question_zoomed, "both_zoomed": both_zoomed}


def verify_scroll_and_next(page):
    # Guarantee scrollable content even when the bundled sample fits both panes.
    page.add_style_tag(content="""
        .question-pane::after, .explanation-pane::after {
            content: "";
            display: block;
            height: 150vh;
            flex-shrink: 0;
        }
    """)
    question = page.locator(".question-pane")
    explanation = page.locator(".explanation-pane")
    for pane in (question, explanation):
        expect(pane).to_have_css("overflow-y", "auto")
        pane.evaluate("(element) => { element.scrollTop = 0; }")
    verify_layout(page, split=True)

    for pane, other in ((question, explanation), (explanation, question)):
        other_top = other.evaluate("element => element.scrollTop")
        scroll_top = pane.evaluate("(element) => { element.scrollTop = 100; return element.scrollTop; }")
        assert scroll_top > 0, f"{pane} did not scroll"
        assert other.evaluate("element => element.scrollTop") == other_top, f"{other} also scrolled"

    button(page, "다음 →").click()
    current_index(page, 1)
    expect(page.locator(".split-right .exp-placeholder")).to_be_visible()
    for pane in (question, explanation):
        assert pane.evaluate("element => element.scrollTop") == 0, f"{pane} retained its scroll position"


def verify_resizer(page):
    resizer = page.locator(".split-resizer")
    left = page.locator(f"{SPLIT} .split-left")
    expect(resizer).to_be_visible()
    handle = resizer.bounding_box()
    x = handle["x"] + handle["width"] / 2
    y = handle["y"] + handle["height"] / 2

    def ratio():
        return page.evaluate(
            "key => JSON.parse(localStorage.getItem(key) || '{}').splitRatio", SETTINGS_KEY
        )

    before_ratio = ratio()
    before_width = left.bounding_box()["width"]
    shift = page.viewport_size["width"] * 0.10
    if x > page.viewport_size["width"] * 0.55:
        shift = -shift
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + shift, y, steps=10)
    page.mouse.up()
    page.wait_for_function(
        "([key, before]) => { const value = JSON.parse(localStorage.getItem(key) || '{}').splitRatio;"
        " return Number.isFinite(value) && value !== before; }",
        arg=[SETTINGS_KEY, before_ratio],
    )
    after_ratio = ratio()
    after_width = left.bounding_box()["width"]
    assert abs(after_width - before_width) > 1, (before_width, after_width)

    page.reload()
    current_index(page, 0)
    verify_layout(page, split=True)
    assert ratio() == after_ratio
    reloaded_width = left.bounding_box()["width"]
    assert math.isclose(reloaded_width, after_width, abs_tol=2), (after_width, reloaded_width)
    return {"before_width": before_width, "after_width": after_width,
            "reloaded_width": reloaded_width, "split_ratio": after_ratio}


def verify_toggle(page):
    expect(page.locator(".notes-box")).to_have_count(0)
    expect(page.locator('[data-option="5"]')).to_have_text("모르는 문제")
    q_pane = page.locator(".question-pane").bounding_box()
    q_img = page.locator(".question-pane img.question").first.bounding_box()
    assert q_img["x"] - q_pane["x"] <= 24, (q_pane["x"], q_img["x"])
    answer = page.locator('[data-option="2"]')
    result = page.locator(".exp-box")
    expect(page.locator(".exp-box.res-ok")).to_be_visible()
    result_text = result.text_content()
    toggle = page.locator('[data-action="toggle-split"]')
    settings = page.locator("#studySettings")

    def switch():
        if not toggle.is_visible():
            page.locator('[data-action="toggle-settings"]').click()
        toggle.click()
        if settings.is_visible():
            settings.get_by_role("button", name="닫기", exact=True).click()

    switch()
    verify_layout(page, split=False)
    tab(page, "explanation").click()
    expect(result).to_be_visible()
    expect(page.locator("img.question").first).to_be_hidden()
    expect(result).to_have_text(result_text)
    tab(page, "question").click()
    expect(page.locator("img.question").first).to_be_visible()
    expect(answer).to_have_class(SELECTED)
    expect(answer).to_be_disabled()

    switch()
    verify_layout(page, split=True)
    expect(result).to_be_visible()
    expect(result).to_have_text(result_text)
    expect(answer).to_have_class(SELECTED)
    expect(answer).to_be_disabled()


def verify_exam(page):
    page.locator("#home").click()
    button(page, "모의시험 시작").click()
    page.wait_for_function("active()?.mode === 'exam' && !active().done")
    answer = page.locator('[data-option="2"]')
    answer.click()
    expect(answer).to_have_class(SELECTED)
    expect(answer).to_be_enabled()
    expect(page.locator(".exp-box")).to_have_count(0)
    expect(button(page, "정답 확인")).to_have_count(0)
    assert page.evaluate("Object.keys(active().results).length") == 0

    submit = button(page, "제출하기")
    if not submit.is_visible():
        omr_opener(page).click()
    page.once("dialog", lambda dialog: dialog.accept())
    submit.click()
    page.wait_for_function("active()?.done")
    if tab(page, "explanation").is_visible():
        tab(page, "explanation").click()
    expect(page.locator(".exp-box")).to_be_visible()
    loaded_image(page, ".exp-box img")


def verify_study(page, name, metrics, out_dir):
    page.once("dialog", lambda dialog: dialog.accept())
    button(page, "예제 가져오기").click()
    page.locator("#view label").filter(has_text="즉시 채점").locator("select").select_option("off")
    button(page, "학습 시작").click()
    current_index(page, 0)
    split = page.viewport_size["width"] >= 720
    metrics.update(verify_layout(page, split))
    grade_question(page, split)
    if out_dir:
        page.screenshot(path=out_dir / f"{name}.png")
    if split:
        metrics["resizer"] = verify_resizer(page)
        verify_toggle(page)
        metrics["image_widths"] = verify_zoom(page)
        verify_scroll_and_next(page)
    else:
        metrics["resize"] = []
        for target in ("fold7_unfolded_768x900", name):
            width, height = VIEWPORTS[target]
            page.set_viewport_size({"width": width, "height": height})
            metrics["resize"].append(verify_layout(page, width >= 720))
            current_index(page, 0)
            if width < 720:
                tab(page, "explanation").click()
                expect(page.locator(".exp-box")).to_be_visible()
                expect(page.locator("img.question").first).to_be_hidden()
                tab(page, "question").click()
                expect(page.locator(".exp-box")).to_be_hidden()
            expect(page.locator("img.question").first).to_be_visible()
            expect(page.locator('[data-option="2"]')).to_have_class(SELECTED)
    verify_exam(page)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, help="Save viewport screenshots and metrics.json")
    out_dir = parser.parse_args().out_dir
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)

    metrics = {}
    failures = []
    handler = partial(QuietHandler, directory=str(ROOT / "app"))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="chrome", headless=True)
                try:
                    for name, (width, height) in VIEWPORTS.items():
                        result = metrics[name] = {"width": width, "height": height}
                        context = browser.new_context(
                            viewport={"width": width, "height": height},
                            has_touch=name.startswith(("ipad_", "fold7_")),
                        )
                        try:
                            page = context.new_page()
                            errors = []
                            page.on("pageerror", lambda error: errors.append(str(error)))
                            page.goto(f"http://127.0.0.1:{server.server_port}/")
                            verify_study(page, name, result, out_dir)
                            assert not errors, errors
                            result["passed"] = True
                            print(f"PASS {name}")
                        except Exception as error:
                            details = f"{type(error).__name__}: {error}"
                            failures.append(f"{name}: {details}")
                            result.update(passed=False, error=details, page_errors=errors)
                            if out_dir:
                                page.screenshot(path=out_dir / f"{name}_failure.png")
                        finally:
                            context.close()
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()

    if out_dir:
        (out_dir / "metrics.json").write_text(
            json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    if failures:
        raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    main()
