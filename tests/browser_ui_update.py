"""Exercise bank discovery and self-grading in an isolated headless Chrome context."""
from functools import partial
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import re
from threading import Thread
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright


APP = Path(__file__).resolve().parents[1] / "app"
CHOICE_TITLE = "Alpha Choice Bank"


class QuietHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        super().do_GET()

    def log_message(self, format, *args):
        pass


def choice_fixture():
    """Derive a choice-only ZIP from the public mixed sample."""
    buffer = BytesIO()
    with ZipFile(APP / "sample.zip") as sample, ZipFile(buffer, "w") as output:
        bank = json.loads(sample.read("bank.json"))
        sample_title = bank["title"]
        question = next(q for q in bank["questions"] if q["type"] == "choice")
        paths = question["images"] + question["explanations"]
        bank.update(id="ui-choice-only", title=CHOICE_TITLE, questions=[question])
        bank["hashes"] = {path: bank["hashes"][path] for path in paths}
        meta = json.dumps(bank, ensure_ascii=False).encode("utf-8")
        output.writestr("bank.json", meta)
        output.writestr("bank.sha256", sha256(meta).hexdigest())
        for path in bank["hashes"]:
            output.writestr(path, sample.read(path))
    return sample_title, buffer.getvalue()


def exercise_ui(page, url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(url)

    sample_title, choice_zip = choice_fixture()
    page.get_by_role("button", name="예제 가져오기", exact=True).click()
    banks = page.locator(".bank-list").get_by_role("button")
    sample = banks.filter(has_text=sample_title)
    expect(sample).to_be_visible()

    with page.expect_file_chooser() as upload:
        page.get_by_role("button", name="문제은행 가져오기", exact=True).click()
    upload.value.set_files({
        "name": "ui-choice.zip",
        "mimeType": "application/zip",
        "buffer": choice_zip,
    })
    choice = banks.filter(has_text=CHOICE_TITLE)
    expect(choice).to_be_visible()

    toolbar = page.locator(".bank-toolbar")
    expect(toolbar).to_be_visible()
    assert toolbar.evaluate(
        "bar => Boolean(bar.compareDocumentPosition(document.querySelector('.bank-list')) & "
        "Node.DOCUMENT_POSITION_FOLLOWING)"
    )
    search = toolbar.locator('input[type="search"][placeholder*="문제은행 검색"]')
    expect(search).to_be_visible()

    toolbar.get_by_role("button", name="실기", exact=True).click()
    expect(banks).to_have_count(1)
    expect(sample).to_be_visible()
    toolbar.get_by_role("button", name="전체", exact=True).click()
    expect(banks).to_have_count(2)
    search.fill("aLpHa cHoIcE")
    expect(banks).to_have_count(1)
    expect(choice).to_be_visible()
    search.fill("no matching bank")
    expect(banks).to_have_count(0)
    search.fill("")
    expect(banks).to_have_count(2)

    sample.click()
    page.get_by_role("button", name="학습 시작", exact=True).click()
    next_question = page.get_by_role("button", name="다음 →", exact=True)
    next_question.click()
    next_question.click()
    row = page.locator(".self-grade-row")
    expect(row).to_have_count(0)
    page.get_by_role("button", name="원문 답안 확인", exact=True).click()
    expect(row).to_be_visible()
    expect(row.get_by_role("button")).to_have_count(2)
    for result in ("정답", "오답"):
        grade = row.get_by_role("button", name=f"자기 채점 · {result}", exact=True)
        grade.click()
        page.wait_for_function("result => active().results['demo-3'] === result", arg=result)
        if result == "정답":
            expect(grade).to_have_class(re.compile(r"\bselected\b"))

    page.locator("#home").click()
    toolbar.get_by_role("button", name="필기", exact=True).click()
    assert errors == [], errors
    expect(banks, "필기 should contain choice-only banks").to_have_count(1)
    expect(choice).to_be_visible()


def main():
    handler = partial(QuietHandler, directory=APP)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="chrome", headless=True)
                try:
                    context = browser.new_context()
                    try:
                        exercise_ui(context.new_page(), f"http://127.0.0.1:{server.server_port}/")
                    finally:
                        context.close()
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join()
    print("PASS bank filters, title search, and practical self-grading in isolated Chrome.")


if __name__ == "__main__":
    main()
