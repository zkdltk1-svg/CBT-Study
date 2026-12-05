"""Exercise the stabilization flows in a fresh, shared two-tab Chrome context."""

import hashlib
import io
import json
import re
import threading
from http.server import ThreadingHTTPServer
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from browser_bank_delete import APP, EMPTY_PROMPT, QuietHandler


def fixture_zip():
    rows = [
        ("2025", "제2회 (2025-05-21)", "회로이론"),
        ("2025", "2회", "전력공학"),
        ("2025", "3회", "전기기기"),
        ("2024", "1회", "전력공학"),
        ("2024", "1-2 combined", "회로이론"),
    ]
    output = io.BytesIO()
    with ZipFile(APP / "sample.zip") as sample, ZipFile(output, "w") as archive:
        bank = json.loads(sample.read("bank.json"))
        question = bank["questions"][0]
        bank.update(id="stabilization", title="Stabilization test bank", questions=[
            dict(question, id=f"stable-{i}", number=i, year=year, round=round_name,
                 subject=subject, certificate="합성 자격증")
            for i, (year, round_name, subject) in enumerate(rows, 1)
        ])
        bank["hashes"] = {path: bank["hashes"][path]
                          for path in question["images"] + question["explanations"]}
        for path in bank["hashes"]:
            archive.writestr(path, sample.read(path))
        metadata = json.dumps(bank, ensure_ascii=False).encode()
        archive.writestr("bank.json", metadata)
        archive.writestr("bank.sha256", hashlib.sha256(metadata).hexdigest())
    return output.getvalue()


def button(page, name):
    return page.get_by_role("button", name=name, exact=True)


def queue_idle(page):
    page.evaluate("async () => { await queue; }")


def assert_scope(page, count):
    expect(page.locator("[data-scope-summary]")).to_contain_text(
        f"선택: {count}문항"
    )


def check_taxonomy(page):
    tree = page.locator(".taxonomy-tree")
    expect(tree).to_be_visible()
    year_section = tree.locator("details").filter(
        has=page.locator("summary").get_by_text(re.compile(r"^2025년?\b"))
    ).last
    summary = year_section.locator(":scope > summary")
    if year_section.evaluate("section => section.open"):
        summary.click()
    expect(year_section).not_to_have_attribute("open", "")
    summary.click()
    expect(year_section).to_have_attribute("open", "")

    # Clear all scopes first, then select specific rounds across years + subject.
    tree.locator('[data-action="clear-all-scopes"]').click()
    assert_scope(page, 0)
    # Expand 2024 year group too so its round checkbox is visible
    y2024 = tree.locator('details.tax-year[data-year="2024"]')
    if not y2024.evaluate("el => el.open"):
        y2024.locator(":scope > summary").click()
    tree.locator('input[data-tax-round="2025::2회"]').check()
    tree.locator('input[data-tax-round="2024::1·2회 통합"]').check()
    tree.locator('input[data-tax-subject="회로이론"]').check()
    assert_scope(page, 2)
    button(page, "학습 시작").click()
    page.wait_for_function("active()?.mode === 'study'")
    assert page.evaluate("active().ids") == ["stable-1", "stable-5"]
    page.locator("#home").click()
    tree.locator('[data-action="select-all-scopes"]').click()
    assert_scope(page, 5)


def check_bookmark_and_unknown(page):
    page.locator('[data-instant="1"]').check()
    button(page, "학습 시작").click()
    page.wait_for_function("active()?.ids[0] === 'stable-1'")
    settings = page.locator("#studySettings")
    page.locator('[data-action="toggle-settings"]').click()
    expect(settings).to_be_visible()
    expect(settings.get_by_text("화면 모드", exact=True)).to_have_count(0)
    expect(settings.get_by_text("이미지 맞춤", exact=True)).to_have_count(0)
    button(settings, "닫기").click()

    bookmark = page.locator('[data-action="toggle-bookmark"]')
    expect(bookmark).to_have_count(1)
    expect(bookmark).to_have_text("☆ 북마크")
    bookmark.click()
    expect(bookmark).to_have_text("★ 북마크")
    page.keyboard.press("5")
    page.wait_for_function("active()?.results['stable-1'] === '오답'")
    assert page.evaluate("active().answers['stable-1']") == "__unknown__"
    assert page.evaluate("records.get(noteKey('stabilization','stable-1')).flag")
    page.locator("#home").click()

    mark = page.locator('[data-subset="mark"]')
    flag = page.locator('[data-subset="flag"]')
    mark.check()
    assert_scope(page, 1)
    flag.check()
    assert_scope(page, 1)
    button(page, "학습 시작").click()
    page.wait_for_function("active()?.ids.length === 1 && active().ids[0] === 'stable-1'")
    expect(bookmark).to_have_text("★ 북마크")
    button(page, "2번").click()
    page.wait_for_function("active()?.results['stable-1'] === '정답'")
    assert page.evaluate(
        "buildHistoryIndex(all('s:'),'stabilization').get('stable-1').results"
    ) == ["정답", "오답"]
    page.locator("#home").click()
    flag.check()
    assert_scope(page, 0)
    flag.uncheck()
    mark.check()
    assert_scope(page, 1)
    page.locator('[data-subset="all"]').check()
    assert_scope(page, 5)


def check_two_tabs(context, page, url, errors):
    # Tab A's home snapshot predates the session Tab B creates in the shared DB.
    other = context.new_page()
    other.on("pageerror", lambda error: errors.append(str(error)))
    other.goto(url)
    button(other, "학습 시작").click()
    other.wait_for_function("active()?.bankId === 'stabilization'")
    page.once("dialog", lambda dialog: dialog.accept())
    button(page, "선택 문제은행 삭제").click()
    expect(page.get_by_text(EMPTY_PROMPT, exact=True)).to_be_visible()
    other.reload()
    expect(other.get_by_text(EMPTY_PROMPT, exact=True)).to_be_visible()
    queue_idle(other)
    assert not other.evaluate("Boolean(active())")
    assert "처리 실패" not in (other.locator("#status").text_content() or "")


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/"
    errors = []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            try:
                context = browser.new_context(service_workers="block")
                page = context.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(url)
                expect(page.get_by_text(EMPTY_PROMPT, exact=True)).to_be_visible()
                page.once("dialog", lambda dialog: dialog.accept())
                with page.expect_file_chooser() as chooser:
                    button(page, "문제은행 가져오기").click()
                chooser.value.set_files({
                    "name": "stabilization.zip",
                    "mimeType": "application/zip",
                    "buffer": fixture_zip(),
                })
                assert_scope(page, 5)
                check_bookmark_and_unknown(page)
                check_taxonomy(page)
                page.locator("#home").click()
                check_two_tabs(context, page, url, errors)
                assert errors == [], errors
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    print("PASS multi-tab deletion, bookmark and unknown review, taxonomy, and study settings.")


if __name__ == "__main__":
    main()
