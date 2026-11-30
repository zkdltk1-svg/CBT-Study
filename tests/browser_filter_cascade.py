"""Verify cascading study filters in headless Chrome with a disposable context."""

import hashlib
import io
import json
import re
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
    def select(label):
        return page.locator(".form-grid label").filter(
            has_text=re.compile(rf"^{re.escape(label)}")
        ).locator("select")

    page.once("dialog", lambda dialog: dialog.accept())
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="문제은행 가져오기", exact=True).click()
    chooser.value.set_files({
        "name": "filter-cascade.zip",
        "mimeType": "application/zip",
        "buffer": synthetic_bank_zip(),
    })
    expect(page.get_by_role("button", name="Synthetic cascade bank · 4문항")).to_be_visible()

    year = select("연도")
    round_select = select("회차")
    subject = select("과목")
    year.select_option("2025")
    expect(round_select.locator("option")).to_have_text(["전체", "2회", "3회"])
    expect(subject.locator("option")).to_have_text(["전체", "회로이론", "전기자기학"])
    subject.select_option("전기자기학")
    round_select.select_option("2회")
    expect(round_select).to_have_value("2회")
    expect(subject.locator("option")).to_have_text(["전체", "회로이론"])
    expect(subject).to_have_value("")
    subject.select_option("회로이론")
    year.select_option("2024")
    expect(round_select).to_have_value("")
    expect(round_select.locator("option:checked")).to_have_text("전체")
    expect(round_select.locator("option")).to_have_text(["전체", "1회", "4회"])
    expect(subject).to_have_value("")
    expect(subject.locator("option")).to_have_text(["전체", "전기기기", "전력공학"])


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
