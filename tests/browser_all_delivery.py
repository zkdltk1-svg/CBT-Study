"""Import all unique local CBT items in disposable Chrome profiles, then verify an offline full restore."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from time import perf_counter

from playwright.sync_api import sync_playwright
from browser_bank_delete import QuietHandler, ThreadingHTTPServer


def run(delivery):
    server = ThreadingHTTPServer(('127.0.0.1', 0), QuietHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f'http://127.0.0.1:{server.server_port}/'
    archives = [next(delivery.glob('소방*1680.zip')), next(delivery.glob('전기*2091.zip')),
                *sorted(delivery.glob('실기-연도별-*/*.zip'))]
    assert len(archives) == 12
    errors = []
    start = perf_counter()

    def step(*args):
        print(round(perf_counter() - start, 1), *args, flush=True)

    def open_page(folder):
        # Never launch the installed browser's real profile. A temporary profile allows
        # Chrome's disk-backed blob store to handle sets larger than incognito memory.
        context = pw.chromium.launch_persistent_context(
            str(root / folder), channel='chrome', headless=True, accept_downloads=True,
            viewport={'width': 1366, 'height': 800}, timeout=30000)
        page = context.pages[0]
        page.set_default_timeout(120000)
        page.on('dialog', lambda d: d.accept())
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(origin)
        page.evaluate('async()=>await queue')
        return page

    def load(page, source, fn):
        page.evaluate("""()=>{let f=document.createElement('input');
          f.type='file'; f.id='localFixture'; document.body.append(f)}""")
        page.locator('#localFixture').set_input_files(str(source.resolve()))
        page.evaluate("""async fn=>{let input=document.querySelector('#localFixture');
          try {await window[fn](input.files[0])} finally {input.remove()}}""", fn)

    def counts(page):
        return page.evaluate("""async()=>{
          const stored = await navigator.storage.estimate();
          return [banks().length, banks().reduce((n,b)=>n+b.questions.length,0),all('s:').length,
            findOrphanedSessions(records).length, Math.round(stored.usage / 1048576)]
        }""")

    def contents(page):
        # IndexedDB returns key order. The live map can still have insertion order.
        return page.evaluate("""()=>Object.fromEntries([...records].filter(
          ([key])=>key.startsWith('s:')||key.startsWith('n:')))""")

    def click(page, name):
        page.get_by_role('button', name=name, exact=True).click()
        page.evaluate('async()=>await queue')

    def home(page):
        page.locator('#home').click()
        page.evaluate('async()=>await queue')

    def verify(page):
        state = counts(page)
        assert state[:4] == [12, 4307, 3, 0], state
        coverage = page.evaluate("""()=>banks().reduce((sum, bank)=>{
          for (const q of bank.questions) {
            if (studyEligible(q)) sum[q.type==='choice'?0:1]++;
          }
          return sum
        },[0,0])""")
        assert coverage == [3771, 536], coverage
        page.evaluate('async()=>await inspectLibrary()')
        step('verified bank / question / session / broken / MiB', state,
             page.locator('#backup-result').inner_text())

    try:
        with TemporaryDirectory(prefix='cbt-release-test-') as temporary, sync_playwright() as pw:
            root = Path(temporary)
            source = open_page('source')
            for i, archive in enumerate(archives):
                load(source, archive, 'loadZip')
                state = counts(source)
                step('import', i + 1, state)
                assert state[0] == i + 1, state
                if i in (0, 1, 11):
                    click(source, '학습 시작')
                    source.wait_for_function("document.querySelector('img.question')?.naturalWidth>0")
                    source.locator('[data-action=toggle-bookmark]').click()
                    source.evaluate('async()=>await queue')
                    if i < 2:
                        click(source, '모르는 문제')
                        click(source, '정답 확인')
                    else:
                        source.locator('textarea').first.fill('합성 실기')
                        click(source, '원문 답안 확인')
                        click(source, '자기 채점 · 정답')
                    home(source)
            verify(source)
            original = contents(source)
            first_order = [key for key in original if key.startswith('s:')]
            backup = root / 'large.cbtbackup'
            with source.expect_download(timeout=300000) as result:
                click(source, '전체 백업')
            result.value.save_as(str(backup))
            step('backup bytes', backup.stat().st_size)
            source.context.close()
            target = open_page('restore')
            assert counts(target)[:4] == [0, 0, 0, 0]
            load(target, backup, 'restore')
            step('restored', counts(target))
            target.wait_for_function("document.querySelector('#offline').dataset.ready==='1'")
            target.context.close()
            # Re-open the database without the earlier download or page, and offline.
            backup.unlink()
            target = open_page('restore')
            target.context.set_offline(True)
            target.reload()
            target.evaluate('async()=>await queue')
            verify(target)
            restored = contents(target)
            differing = [key[:2] for key in original.keys() | restored.keys()
                         if original.get(key) != restored.get(key)]
            step('reordered', first_order != [key for key in restored if key.startswith('s:')],
                 'different session or note rows', len(differing))
            assert not differing, differing
            visited = set()
            for index in range(3):
                target.locator('.session-list button').nth(index).click()
                target.evaluate('async()=>await queue')
                target.wait_for_function("document.querySelector('img.question')?.naturalWidth>0")
                assert target.evaluate("active().results[active().ids[0]] in {'오답':1,'정답':1}")
                visited.add(target.evaluate('active().id'))
                home(target)
            assert len(visited) == 3
            target.context.close()
            assert not errors, errors
            step('PASS all 4,307 eligible questions and three graded sessions restored offline')
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('delivery', type=Path)
    run(parser.parse_args().delivery)
