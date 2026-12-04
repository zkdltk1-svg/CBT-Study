"""Check responsive study controls in disposable headless Chrome contexts."""

import argparse
import json
import re
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
VIEWPORTS = {
    "laptop_1366x768": (1366, 768),
    "ipad_pro_landscape_1366x1024": (1366, 1024),
    "ipad_pro_portrait_1024x1366": (1024, 1366),
    "fold7_folded_344x882": (344, 882),
    "fold7_unfolded_768x900": (768, 900),
}
SETTINGS_KEY = "cbt-ui-settings-v1"
MEMO = "Study UI regression memo"
SELECTED = re.compile(r"\bselected\b")


def current_index(page, index):
    page.wait_for_function("index => active()?.index === index", arg=index)


def settings(page):
    return page.evaluate("key => JSON.parse(localStorage.getItem(key))", SETTINGS_KEY)


def assert_no_overflow(page, width):
    scroll_width = page.evaluate(
        "() => Math.max(document.documentElement.scrollWidth, document.body.scrollWidth)"
    )
    assert scroll_width <= width, f"Page scroll width {scroll_width}px exceeds {width}px"
    return scroll_width


def measure_layout(page, width, height):
    header = page.locator(".study-header")
    bar = page.locator(".study-bottom-bar")
    expect(header).to_be_visible()
    expect(bar).to_be_in_viewport(ratio=1)
    header_height = header.bounding_box()["height"]
    limit = 76 if width == 344 else 64
    assert header_height <= limit, f"Study header {header_height}px exceeds {limit}px"

    buttons = bar.locator("button:visible")
    assert buttons.count(), "Study bottom bar has no visible buttons"
    sizes = [button.bounding_box() for button in buttons.all()]
    for size in sizes:
        assert size["width"] >= 44 and size["height"] >= 44, size
    return {
        "width": width,
        "height": height,
        "header_height": header_height,
        "bottom_bar_height": bar.bounding_box()["height"],
        "min_button_width": min(size["width"] for size in sizes),
        "min_button_height": min(size["height"] for size in sizes),
        "scroll_width": assert_no_overflow(page, width),
    }


def verify_focus_and_keyboard(page):
    focus = page.get_by_role("button", name=re.compile(r"집중|focus", re.I))
    normal = page.get_by_role("button", name=re.compile(r"일반|집중.*해제|normal", re.I))
    memo = page.get_by_placeholder("이 문항에 메모 남기기")
    page.keyboard.press("ArrowRight")
    current_index(page, 1)
    page.keyboard.press("ArrowLeft")
    current_index(page, 0)
    for number in range(1, 5):
        page.keyboard.press(str(number))
        expect(page.locator(f'[data-option="{number}"]')).to_have_class(SELECTED)

    page.keyboard.press("ArrowRight")
    current_index(page, 1)
    page.keyboard.press("4")
    selected_answer = page.locator('[data-option="4"].selected')
    expect(selected_answer).to_be_visible()
    memo.fill(MEMO)
    toast = page.locator(".toast:visible").filter(has_text="메모 저장 완료")
    expect(toast).to_be_visible()
    expect(toast).to_be_hidden(timeout=6000)

    settings_btn = page.locator('[data-action="toggle-settings"]')
    settings_panel = page.locator("#studySettings")
    def open_settings():
        if not settings_panel.is_visible():
            settings_btn.click()
            expect(settings_panel).to_be_visible()

    before = settings(page)
    open_settings()
    focus.click()
    saved = settings(page)
    assert isinstance(saved, dict) and saved.get("layoutMode") == "focus", saved
    current_index(page, 1)
    expect(selected_answer).to_be_visible()

    open_settings()
    normal.click()
    assert settings(page).get("layoutMode") == "normal"
    current_index(page, 1)
    expect(selected_answer).to_be_visible()
    expect(memo).to_have_value(MEMO)

    open_settings()
    focus.click()
    saved = settings(page)
    page.reload()
    assert settings(page) == saved
    current_index(page, 1)
    expect(selected_answer).to_be_visible()
    open_settings()
    normal.click()
    expect(memo).to_have_value(MEMO)
    if settings_panel.is_visible():
        settings_btn.click()


def omr_opener(page):
    return page.locator('[data-action="toggle-omr"]')


def verify_omr(page):
    drawer = page.locator(".omr-drawer")
    jump = drawer.locator(".omr-jump-input")
    opener = omr_opener(page)
    close = drawer.get_by_role("button", name=re.compile(r"닫기|close", re.I))
    if drawer.is_visible():
        close.click()
    expect(drawer).to_be_hidden()
    opener.click()
    expect(drawer).to_be_visible()
    expect(jump).to_be_visible()
    close.click()
    expect(drawer).to_be_hidden()
    opener.click()
    jump.fill("1")
    jump.press("Enter")
    current_index(page, 0)
    if drawer.is_visible():
        close.click()
    expect(drawer).to_be_hidden()


def verify_images(page):
    image = page.locator("#view img.question").first
    expect(image).to_be_visible()
    page.wait_for_function("() => document.querySelector('#view img.question')?.naturalWidth > 0")
    settings_btn = page.locator('[data-action="toggle-settings"]')
    settings_panel = page.locator("#studySettings")
    if not settings_panel.is_visible():
        settings_btn.click()
        expect(settings_panel).to_be_visible()
    fit = settings_panel.get_by_role("button", name="너비 맞춤", exact=True)
    fit.click()
    settings_btn.click()
    assert_no_overflow(page, page.viewport_size["width"])
    image.click()
    zoom = page.locator("#zoom")
    expect(zoom).to_be_visible()
    expanded = zoom.locator("img")
    expect(expanded).to_be_visible()
    assert expanded.bounding_box()["width"] > image.bounding_box()["width"]
    zoom.get_by_role("button", name="닫기", exact=True).click()
    expect(zoom).to_be_hidden()


def verify_exam(page):
    page.locator("#home").click()
    page.get_by_role("button", name="모의시험 시작", exact=True).click()
    page.wait_for_function("active()?.mode === 'exam' && !active().done")
    answer = page.locator('[data-option="2"]')
    expect(answer).to_be_visible()
    answer.click()
    expect(answer).to_have_class(SELECTED)
    explanation = page.locator(".exp-box")
    expect(explanation).to_have_count(0)
    expect(page.get_by_role("button", name="정답 확인", exact=True)).to_have_count(0)
    assert page.evaluate("Object.keys(active().results).length") == 0
    submit = page.get_by_role("button", name="제출하기", exact=True)
    if not submit.is_visible():
        omr_opener(page).click()
    page.once("dialog", lambda dialog: dialog.accept())
    submit.click()
    expect(explanation).to_be_visible()


def verify_study(page, name, size, metrics, out_dir):
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="예제 가져오기", exact=True).click()
    page.locator("#view label").filter(has_text="즉시 채점").locator("select").select_option("off")
    page.get_by_role("button", name="학습 시작", exact=True).click()
    current_index(page, 0)
    metrics.update(measure_layout(page, *size))
    if out_dir:
        page.screenshot(path=out_dir / f"{name}.png")
    verify_focus_and_keyboard(page)
    verify_omr(page)
    verify_images(page)

    if name == "fold7_folded_344x882":
        metrics["resize"] = []
        for target in ("fold7_unfolded_768x900", name):
            width, height = VIEWPORTS[target]
            page.set_viewport_size({"width": width, "height": height})
            page.wait_for_function("width => window.innerWidth === width", arg=width)
            metrics["resize"].append(measure_layout(page, width, height))
            current_index(page, 0)
            expect(page.locator('[data-option="4"]')).to_have_class(SELECTED)
    verify_exam(page)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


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
                    for name, size in VIEWPORTS.items():
                        width, height = size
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
                            verify_study(page, name, size, result, out_dir)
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
