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
IMAGES = {"question": ".question-pane img.question", "explanation": ".explanation-pane .exp-box img"}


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


def assert_no_notes(page):
    expect(page.locator(".notes-box")).to_have_count(0)


def select_unknown(page):
    answer = page.locator('[data-option="5"]')
    expect(answer).to_be_visible()
    expect(answer).to_have_text("모르는 문제")
    expect(page.locator('[data-option="4"] + [data-option="5"]')).to_have_count(1)
    page.keyboard.press("5")
    page.wait_for_function("active()?.answers[active().ids[active().index]] === '__unknown__'")
    expect(answer).to_have_class(SELECTED)
    return answer


def assert_concealed(page):
    expect(page.locator(".exp-box")).to_have_count(0)
    expect(page.locator(".exp-placeholder")).to_have_count(1)
    assert page.evaluate("Object.keys(active().results).length") == 0
    assert_no_notes(page)


def show_pane(page, name):
    target = tab(page, name)
    if target.is_visible():
        target.click()


def assert_graded(page):
    page.wait_for_function("active()?.results[active().ids[active().index]] === '오답'")
    show_pane(page, "explanation")
    result = page.locator(".exp-box.res-bad")
    expect(result).to_be_visible()
    expect(result).to_contain_text("오답")
    expect(result).to_contain_text("모르는 문제")
    assert_no_notes(page)


def grade_question(page):
    assert_concealed(page)
    answer = select_unknown(page)
    expect(answer).to_be_enabled()
    assert_concealed(page)
    button(page, "정답 확인").click()
    assert_graded(page)
    expect(answer).to_be_disabled()


def measure_images(page):
    metrics = {}
    for name, selector in IMAGES.items():
        pane = page.locator(f".{name}-pane")
        if not pane.is_visible():
            continue
        image = loaded_image(page, selector).bounding_box()
        size = pane.evaluate("""pane => ({
            client_width: pane.clientWidth,
            scroll_width: pane.scrollWidth,
            x: pane.getBoundingClientRect().x
        })""")
        size["image_width"] = image["width"]
        assert 0 < size["image_width"] <= size["client_width"], (name, size)
        assert size["scroll_width"] <= size["client_width"], (name, size)
        if name == "question":
            size["image_left_offset"] = image["x"] - size["x"]
            assert 0 <= size["image_left_offset"] <= 24, size
        metrics[name] = size

    document = page.evaluate("""() => ({
        client_width: document.documentElement.clientWidth,
        scroll_width: document.documentElement.scrollWidth
    })""")
    assert document["scroll_width"] <= document["client_width"], document
    return {**metrics, "document": document}


def measure_both_panes(page):
    show_pane(page, "question")
    metrics = measure_images(page)
    if "explanation" not in metrics:
        show_pane(page, "explanation")
        metrics.update(measure_images(page))
    assert "question" in metrics and "explanation" in metrics, metrics
    return metrics


def verify_zoom(page):
    metrics = {}
    for name, prefix in (("question", "question"), ("explanation", "exp")):
        show_pane(page, name)
        zoom_in = page.locator(f'[data-zoom="{prefix}-in"]')
        zoom_out = page.locator(f'[data-zoom="{prefix}-out"]')
        label = zoom_in.locator("..").locator("span")
        expect(label).to_have_text("100%")
        expect(zoom_in).to_be_disabled()
        initial = measure_images(page)[name]["image_width"]
        percent, previous = 100, initial
        sizes = {"out": [], "in": []}

        for direction, control, endpoint in (("out", zoom_out, 40), ("in", zoom_in, 100)):
            while percent != endpoint:
                control.click()
                new_percent = int(label.inner_text().strip().removesuffix("%"))
                assert 40 <= new_percent <= 100, (name, new_percent)
                width = measure_images(page)[name]["image_width"]
                if direction == "out":
                    assert new_percent < percent and width < previous, (name, percent, new_percent, previous, width)
                else:
                    assert new_percent > percent and previous < width <= initial + 1, (name, percent, new_percent, previous, width)
                sizes[direction].append({"percent": new_percent, "image_width": width})
                percent, previous = new_percent, width

        expect(zoom_in).to_be_disabled()
        assert math.isclose(previous, initial, abs_tol=1), (name, initial, previous)
        metrics[name] = {"initial": initial, **sizes}
    return metrics


def verify_scroll_and_next(page):
    # Guarantee scrollable content even when the bundled sample fits both panes.
    spacer = page.add_style_tag(content="""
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
    spacer.evaluate("element => element.remove()")
    assert_no_notes(page)


def verify_ratios(page):
    metrics = {}
    workspace = page.locator(SPLIT)
    left = workspace.locator(".split-left")
    resizer = workspace.locator(".split-resizer")
    for ratio in (30, 40, 50, 60, 70):
        expect(resizer).to_be_visible()
        handle = resizer.bounding_box()
        bounds = workspace.bounding_box()
        y = handle["y"] + handle["height"] / 2
        page.mouse.move(handle["x"] + handle["width"] / 2, y)
        page.mouse.down()
        page.mouse.move(bounds["x"] + bounds["width"] * ratio / 100, y, steps=10)
        page.mouse.up()
        page.wait_for_function(
            "([key, ratio]) => JSON.parse(localStorage.getItem(key) || '{}').splitRatio === ratio",
            arg=[SETTINGS_KEY, ratio],
        )
        verify_layout(page, split=True)
        left_width = left.bounding_box()["width"]
        # The splitter and grid padding can take a few pixels out of the track budget.
        assert abs(left_width / bounds["width"] * 100 - ratio) <= 2, (ratio, left_width, bounds)
        metrics[f"{ratio}:{100 - ratio}"] = {"left_width": left_width, **measure_both_panes(page)}

    page.reload()
    current_index(page, 0)
    assert_graded(page)
    assert math.isclose(left.bounding_box()["width"], left_width, abs_tol=2)
    return metrics


def verify_resize(page):
    metrics = {}
    for name in ("fold7_unfolded_768x900", "fold7_folded_344x882"):
        width, height = VIEWPORTS[name]
        page.set_viewport_size({"width": width, "height": height})
        layout = verify_layout(page, width >= 720)
        current_index(page, 0)
        assert_graded(page)
        expect(page.locator('[data-option="5"]')).to_have_class(SELECTED)
        metrics[name] = {**layout, **measure_both_panes(page)}
    return metrics


def start_study(page, instant):
    page.locator("#view label").filter(has_text="즉시 채점").locator("select").select_option(
        "on" if instant else "off"
    )
    button(page, "학습 시작").click()
    page.wait_for_function(
        "instant => active()?.mode === 'study' && active().instant === instant", arg=instant
    )
    show_pane(page, "question")


def verify_instant(page):
    page.locator("#home").click()
    start_study(page, instant=True)
    assert_concealed(page)
    expect(button(page, "정답 확인")).to_have_count(0)
    select_unknown(page)
    assert_graded(page)


def verify_exam(page):
    page.locator("#home").click()
    button(page, "모의시험 시작").click()
    page.wait_for_function("active()?.mode === 'exam' && !active().done")
    show_pane(page, "question")
    assert_concealed(page)
    answer = select_unknown(page)
    expect(answer).to_be_enabled()
    expect(button(page, "정답 확인")).to_have_count(0)
    assert_concealed(page)

    submit = button(page, "제출하기")
    if not submit.is_visible():
        omr_opener(page).click()
    page.once("dialog", lambda dialog: dialog.accept())
    submit.click()
    page.wait_for_function("active()?.done")
    assert_graded(page)
    expect(answer).to_be_disabled()


def verify_study(page, name, metrics, out_dir):
    page.once("dialog", lambda dialog: dialog.accept())
    button(page, "예제 가져오기").click()
    start_study(page, instant=False)
    current_index(page, 0)
    split = page.viewport_size["width"] >= 720
    metrics.update(verify_layout(page, split))
    grade_question(page)
    metrics["manual"] = "오답"
    metrics["initial_images"] = measure_both_panes(page)
    if out_dir:
        page.screenshot(path=out_dir / f"{name}.png")
    metrics["zoom"] = verify_zoom(page)
    if split:
        metrics["ratios"] = verify_ratios(page)
        verify_scroll_and_next(page)
        metrics["independent_scroll"] = True
    else:
        metrics["resize"] = verify_resize(page)
    verify_instant(page)
    metrics["instant"] = "오답"
    verify_exam(page)
    metrics["exam"] = "오답"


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
