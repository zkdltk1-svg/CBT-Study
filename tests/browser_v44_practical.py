"""Isolated Chrome E2E test for V4.4 practical (self-grade) source-bound bank ZIPs.

Uses a fresh non-persistent Chrome context over localhost HTTP. Never touches
any real user browser profile or IndexedDB.
"""
import argparse
import base64
import json
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def verify_practical_bank(zip_path: Path, expected_count: int) -> dict:
    app_dir = ROOT / "app"

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(app_dir), **kwargs)

        def log_message(self, *args):
            pass

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/"
    errors: list[str] = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True, timeout=20000)
            try:
                ctx = browser.new_context()
                page = ctx.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("dialog", lambda d: d.accept())
                page.goto(url)
                page.wait_for_function("!!db")

                encoded = base64.b64encode(zip_path.read_bytes()).decode("ascii")
                imp = page.evaluate(
                    """async d => {
                        try {
                            await loadZip(await (await fetch('data:application/zip;base64,' + d)).blob());
                            const b = banks()[0];
                            return {
                                ok: true,
                                id: b.id,
                                version: b.version,
                                total: b.questions.length,
                                eligible: b.questions.filter(studyEligible).length
                            };
                        } catch (e) {
                            return { ok: false, error: String(e) };
                        }
                    }""",
                    encoded,
                )
                assert imp["ok"], imp
                assert imp["total"] == expected_count, imp
                assert imp["eligible"] == expected_count, imp

                # 1. Study mode: enter answer, reveal original answer/explanation, self-grade 정답
                page.get_by_role("button", name="학습 시작", exact=True).click()
                page.get_by_placeholder("풀이 또는 답안 입력").fill("실기 테스트 답안")
                page.get_by_role("button", name="원문 답안 확인", exact=True).click()
                page.get_by_role("heading", name="채점 제외 · 정답 및 해설", exact=True).wait_for()
                exp_imgs = page.locator("section img.question").count()
                assert exp_imgs >= 2, f"Expected problem + explanation images, got {exp_imgs}"
                page.get_by_role("button", name="자기 채점 · 정답", exact=True).click()
                page.wait_for_function("active()?.results?.[active().ids[0]] === '정답'")
                assert page.evaluate("active().results[active().ids[0]]") == "정답"

                # 2. Mock exam mode: answer concealed until submit, then post-exam self-grade works
                page.locator("#home").click()
                page.wait_for_function("homeShown === true")
                page.get_by_role("button", name="모의시험 시작", exact=True).click()
                page.wait_for_function("!!active() && active().mode === 'exam'")
                assert page.evaluate("active().ids.length") == expected_count
                assert page.get_by_text("정답 및 해설").count() == 0
                page.get_by_role("button", name="제출하기", exact=True).click()
                page.wait_for_function("active()?.done === true")
                page.get_by_role("button", name="자기 채점 · 오답", exact=True).click()
                page.wait_for_function("active()?.results?.[active().ids[0]] === '오답'")
                assert page.evaluate("active().results[active().ids[0]]") == "오답"

                # 3. Reload persistence
                page.reload()
                page.wait_for_function("!!db && !!active()")
                assert page.evaluate("active().results[active().ids[0]]") == "오답"
                assert not errors, errors
                ctx.close()
                return {
                    "status": "PASS",
                    "zip": zip_path.name,
                    "bank_id": imp["id"],
                    "version": imp["version"],
                    "total": imp["total"],
                    "eligible": imp["eligible"],
                    "study_self_grade": "정답",
                    "exam_post_submit_self_grade": "오답",
                    "reload_persisted": True,
                    "errors": errors,
                }
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("zip_path", type=Path)
    ap.add_argument("--expected-count", type=int, required=True)
    args = ap.parse_args()
    res = verify_practical_bank(args.zip_path, args.expected_count)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
