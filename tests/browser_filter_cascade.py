"""Verify year, round, and subject tree filters in headless Chrome with a disposable context."""

import hashlib
import io
import json
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

APP = Path(__file__).resolve().parents[1] / "app"


def synthetic_bank_zip():
    output = io.BytesIO()
    with ZipFile(APP / "sample.zip") as sample, ZipFile(output, "w") as archive:
        bank = json.loads(sample.read("bank.json"))
        question = bank["questions"][0]
        bank.update(id="filter-cascade", title="Synthetic cascade bank")
        bank["questions"] = [
            dict(question, id=f"cascade-{number}", number=number, year=year,
                 round=round_label, subject=subject)
            for number, (year, round_label, subject) in enumerate([
                ("2025", "2회", "회로이론"),
                ("2024", "1회", "전기기기"),
                ("2025", "3회", "전기자기학"),
                ("2024", "4회", "전력공학"),
            ], start=1)
        ]
        paths = question["images"] + question["explanations"]
        bank["hashes"] = {path: bank["hashes"][path] for path in paths}
        for path in paths:
            archive.writestr(path, sample.read(path))
        metadata = json.dumps(bank, ensure_ascii=False).encode("utf-8")
        archive.writestr("bank.json", metadata)
        archive.writestr("bank.sha256", hashlib.sha256(metadata).hexdigest())
    return output.getvalue()


def verify_cascade(page):
    page.once("dialog", lambda dialog: dialog.accept())
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="문제은행 가져오기", exact=True).click()
    chooser.value.set_files({
        "name": "filter-cascade.zip",
        "mimeType": "application/zip",
        "buffer": synthetic_bank_zip(),
    })
    expect(page.get_by_role("button", name="Synthetic cascade bank · 4문항")).to_be_visible()

    tree = page.locator(".taxonomy-tree")
    expect(tree.locator("[data-tax-year]")).to_have_count(2)
    expect(tree.locator('[data-year="2025"] [data-tax-round]')).to_have_count(2)
    expect(tree.locator('[data-year="2024"] [data-tax-round]')).to_have_count(2)
    expect(tree.locator("[data-tax-subject]")).to_have_count(4)
    summary = tree.locator("[data-scope-summary]")
    tree.locator('[data-action="clear-all-scopes"]').click()
    expect(summary).to_contain_text("선택: 0문항")

    tree.locator('[data-tax-year="2025"]').check()
    year = tree.locator('[data-year="2025"]')
    if year.get_attribute("open") is None:
        year.locator(":scope > summary").click()
    tree.locator('[data-tax-subject="전기자기학"]').check()
    expect(summary).to_contain_text("선택: 1문항")
    tree.locator('[data-tax-round="2025::3회"]').uncheck()
    expect(tree.locator('[data-tax-year="2025"]')).to_have_js_property("indeterminate", True)
    expect(summary).to_contain_text("선택: 0문항")
    tree.locator('[data-tax-subject="회로이론"]').check()
    expect(summary).to_contain_text("선택: 1문항")

    tree.locator('[data-tax-round="2025::2회"]').uncheck()
    tree.locator('[data-tax-year="2024"]').check()
    expect(summary).to_contain_text("선택: 0문항")
    tree.locator('[data-tax-subject="전기기기"]').check()
    tree.locator('[data-tax-subject="전력공학"]').check()
    expect(summary).to_contain_text("선택: 2문항")
    page.get_by_role("button", name="학습 시작", exact=True).click()
    page.wait_for_function("active()?.ids.length === 2")
    assert page.evaluate("active().ids") == ["cascade-2", "cascade-4"]


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def main():
    handler = partial(QuietHandler, directory=str(APP))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="chrome", headless=True)
                try:
                    with browser.new_context() as context:
                        page = context.new_page()
                        errors = []
                        page.on("pageerror", lambda error: errors.append(str(error)))
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        verify_cascade(page)
                        assert errors == [], errors
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()
    print("PASS isolated Chrome cascading year, round, and subject filters.")


if __name__ == "__main__":
    main()
