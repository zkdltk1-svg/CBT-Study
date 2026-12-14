"""Run with Python and Playwright to check multi-tab record safety in isolated Chrome."""

import hashlib
import json
import re
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from browser_bank_delete import EMPTY_PROMPT, QuietHandler, stored_bank_and_session_keys


BOOKMARK = '[data-action="toggle-bookmark"]'


def persisted_rows(page):
    return dict(page.evaluate(
        """() => new Promise((resolve, reject) => {
            const tx = db.transaction('items');
            const store = tx.objectStore('items');
            const keys = store.getAllKeys();
            const values = store.getAll();
            tx.oncomplete = () => resolve(keys.result.map((key, i) => [key, values.result[i]]));
            tx.onabort = () => reject(tx.error);
        })"""
    ))


class RecordsSafetyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
        cls.addClassCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join, 5)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}/"
        playwright = cls.enterClassContext(sync_playwright())
        cls.browser = playwright.chromium.launch(channel="chrome", headless=True, timeout=20000)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.context = self.browser.new_context(service_workers="block")
        self.addCleanup(self.context.close)
        self.errors = []
        self.stale = self.open_tab()
        expect(self.stale.get_by_text(EMPTY_PROMPT, exact=True)).to_be_visible()
        self.stale.once("dialog", lambda dialog: dialog.accept())
        self.stale.get_by_role("button", name="예제 가져오기", exact=True).click()
        expect(self.stale.locator(".bank-list button")).to_have_count(1)

    def tearDown(self):
        self.assertEqual(self.errors, [], "Unexpected browser errors")

    def open_tab(self):
        page = self.context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda error: self.errors.append(str(error)))
        page.goto(self.url)
        return page

    def start_study(self, page):
        page.get_by_role("button", name="학습 시작", exact=True).click()
        expect(page.locator(BOOKMARK)).to_have_text("☆ 북마크")

    def delete_from_stale_tab(self, before_accept=None):
        prompts = []

        def respond(dialog):
            if dialog.type != "confirm":
                dialog.dismiss()
                return
            prompts.append(dialog.message)
            if len(prompts) > 1:
                dialog.dismiss()
                return
            try:
                if before_accept:
                    before_accept()
            except BaseException:
                dialog.dismiss()
                raise
            dialog.accept()

        self.stale.on("dialog", respond)
        self.stale.get_by_role("button", name="선택 문제은행 삭제", exact=True).click()
        self.stale.evaluate("async () => { await queue; }")
        return prompts

    def test_backup_contains_other_tabs_saved_session_and_bookmark(self):
        full_backup_tab = self.open_tab()
        expect(full_backup_tab.locator(".bank-list button")).to_have_count(1)
        writer = self.open_tab()
        self.start_study(writer)
        writer.locator(BOOKMARK).click()
        expect(writer.locator(BOOKMARK)).to_have_text("★ 북마크")
        rows = persisted_rows(writer)
        session_key, = (key for key in rows if key.startswith("s:"))
        session = rows[session_key]
        question_id = session["ids"][0]
        note_key = "n:" + json.dumps([session["bankId"], question_id], separators=(",", ":"), ensure_ascii=False)
        self.assertTrue(rows[note_key]["mark"])
        self.assertTrue(session["marked"][question_id])

        for page, label in ((self.stale, "학습 기록 백업"), (full_backup_tab, "전체 백업")):
            with self.subTest(backup=label):
                with page.expect_download() as download:
                    page.get_by_role("button", name=label, exact=True).click()
                pack = json.loads(Path(download.value.path()).read_text(encoding="utf-8"))
                self.assertEqual(hashlib.sha256(pack["payload"].encode("utf-8")).hexdigest(), pack["sha256"])
                backup_rows = dict(json.loads(pack["payload"]))
                for key in (session_key, note_key):
                    with self.subTest(record=key):
                        self.assertEqual(backup_rows.get(key), rows[key], f"Missing or stale backup row {key}")

    def test_cleared_mark_overrides_old_sessions_after_restart(self):
        p = self.stale
        self.start_study(p)
        p.locator(BOOKMARK).click()
        expect(p.locator(BOOKMARK)).to_have_text("★ 북마크")
        original = p.evaluate('active().id')
        p.locator('#home').click()
        p.get_by_role("button", name="학습 시작", exact=True).click()
        expect(p.locator(BOOKMARK)).to_have_text("★ 북마크")
        p.locator(BOOKMARK).click()
        expect(p.locator(BOOKMARK)).to_have_text("☆ 북마크")
        p.locator('#home').click()
        p.evaluate("async()=>await queue")
        p.reload()
        expect(p.locator('.session-list button')).to_have_count(2)
        visited = set()
        for index in (0, 1):
            p.locator('.session-list button').nth(index).click()
            expect(p.locator(BOOKMARK)).to_have_text("☆ 북마크")
            visited.add(p.evaluate('active().id'))
            p.locator('#home').click()
            p.evaluate("async()=>await queue")
        self.assertIn(original, visited)
        self.assertEqual(len(visited), 2)
        self.assertTrue(p.evaluate("id=>records.get('s:'+id).marked['demo-1']", original))
        self.assertFalse(p.evaluate("linkedNote(banks()[0].id, 'demo-1').mark"))

    def test_stale_delete_uses_current_session_count_or_preserves_records(self):
        writer = self.open_tab()
        self.start_study(self.stale)
        self.stale.locator("#home").click()
        self.start_study(writer)
        before = persisted_rows(writer)
        self.assertEqual(sum(key.startswith("s:") for key in before), 2)

        prompts = self.delete_from_stale_tab()
        after = persisted_rows(writer)
        if after != before:
            self.assertRegex(prompts[0] if prompts else "", r"학습 기록\s+2건")
            self.assertEqual(stored_bank_and_session_keys(writer), [])

    def test_session_update_during_confirmation_cancels_deletion(self):
        writer = self.open_tab()
        self.start_study(writer)
        self.stale.reload()
        expect(self.stale.locator(BOOKMARK)).to_be_visible()
        self.stale.locator("#home").click()
        before = persisted_rows(writer)
        session_key, = (key for key in before if key.startswith("s:"))
        updated = None

        def update_session():
            nonlocal updated
            writer.get_by_role("button", name="다음 →", exact=True).click()
            expect(writer.locator(".sf-progress")).to_have_text(re.compile(r"^2/"), timeout=5000)
            updated = persisted_rows(writer)

        prompts = self.delete_from_stale_tab(update_session)
        self.assertRegex(prompts[0] if prompts else "", r"학습 기록\s+1건")
        self.assertIsNotNone(updated)
        self.assertEqual(set(updated), set(before))
        self.assertEqual(updated[session_key]["index"], 1)
        after = persisted_rows(writer)
        self.assertEqual(set(after), set(updated), "Deletion removed rows after a concurrent session update")
        self.assertEqual(after, updated, "The bank and concurrently updated session must survive")


if __name__ == "__main__":
    unittest.main(verbosity=2)
