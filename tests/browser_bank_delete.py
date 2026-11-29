"""Verify bank deletion in an isolated headless Chrome context over localhost."""

import re
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

APP = Path(__file__).resolve().parents[1] / "app"
EMPTY_PROMPT = "교재에서 변환한 ZIP을 가져오거나 예제 3문항으로 시작하세요."


class QuietHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(APP), **kwargs)

    def do_GET(self):
        if self.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        super().do_GET()

    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def stored_bank_and_session_keys(page):
    return page.evaluate(
        """() => new Promise((resolve, reject) => {
            const store = db.transaction('items').objectStore('items');
            const keys = store.getAllKeys();
            keys.onsuccess = () => resolve(keys.result.filter(key => /^[bs]:/.test(key)));
            keys.onerror = () => reject(keys.error);
        })"""
    )


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    errors = []
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True, timeout=20000)
            try:
                context = browser.new_context()
                page = context.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                expect(page.get_by_text(EMPTY_PROMPT, exact=True)).to_be_visible()

                page.once("dialog", lambda dialog: dialog.accept())
                page.get_by_role("button", name="예제 가져오기", exact=True).click()
                bank_buttons = page.locator(".bank-list").get_by_role("button")
                expect(bank_buttons).to_have_count(1)
                page.get_by_role("button", name="학습 시작", exact=True).click()
                page.wait_for_function("active()?.mode === 'study'")
                page.locator("#home").click()
                delete_button = page.locator(".bank-actions").get_by_role(
                    "button", name="선택 문제은행 삭제", exact=True
                )
                expect(delete_button).to_be_visible()
                before = stored_bank_and_session_keys(page)
                assert sorted(key[:2] for key in before) == ["b:", "s:"], before

                with page.expect_event("dialog") as canceled:
                    page.once("dialog", lambda dialog: dialog.dismiss())
                    delete_button.click()
                assert canceled.value.type == "confirm"
                page.evaluate("async () => { await queue; }")
                expect(bank_buttons).to_have_count(1)
                assert stored_bank_and_session_keys(page) == before

                with page.expect_event("dialog") as confirmed:
                    page.once("dialog", lambda dialog: dialog.accept())
                    delete_button.click()
                assert confirmed.value.type == "confirm"
                expect(bank_buttons).to_have_count(0)
                expect(page.get_by_text(EMPTY_PROMPT, exact=True)).to_be_visible()
                expect(page.locator("#status")).to_have_text(re.compile("삭제 완료"))
                expect(delete_button).to_have_count(0)

                page.reload()
                expect(page.get_by_text(EMPTY_PROMPT, exact=True)).to_be_visible()
                assert stored_bank_and_session_keys(page) == []
                assert errors == [], errors
                context.close()
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    print("PASS bank deletion cancellation, confirmation, and IndexedDB persistence.")


if __name__ == "__main__":
    main()
