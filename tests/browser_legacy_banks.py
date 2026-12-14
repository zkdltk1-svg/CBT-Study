"""Compare the rendered PNGs of previously reviewed format 1 banks in disposable Chrome contexts."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import threading
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

from browser_bank_delete import QuietHandler, ThreadingHTTPServer


RENDER = """async () => {
    const s = active(), b = records.get(s.bank), qs = questionIndex(b).byId;
    await change(t => {
        for (const id of t.ids) {
            const q = qs.get(id);
            if (q.type === 'choice') t.answers[id] = q.answer.ids[0];
        }
    });
    await finish(true);
    async function digest(im) {
        await im.decode();
        if (!im.naturalWidth || !im.naturalHeight) throw Error('Empty image');
        const body = await (await fetch(im.src)).arrayBuffer();
        const bytes = await crypto.subtle.digest('SHA-256', body);
        return Array.from(new Uint8Array(bytes), x => x.toString(16).padStart(2, '0')).join('');
    }
    const rows = [];
    for (let i = 0; i < s.ids.length; i++) {
        const id = s.ids[i];
        if (i) await change(t => t.index = i);
        await Promise.all(screenImages);
        if (qs.get(id).type === 'choice' && active().results[id] !== '정답')
            throw Error('Choice result disagrees with the stored answer');
        const hashes = await Promise.all([...document.querySelectorAll('img.question')].map(digest));
        rows.push([id, hashes]);
    }
    return rows;
}"""


def check(browser, origin, path):
    errors = []
    context = browser.new_context(viewport={'width': 1366, 'height': 768})
    try:
        page = context.new_page()
        page.on('dialog', lambda d: d.accept())
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(origin)
        page.evaluate('async () => await queue')
        page.evaluate("""() => {
            const input = document.createElement('input');
            input.type = 'file';
            input.id = 'fixture';
            document.body.append(input);
        }""")
        page.locator('#fixture').set_input_files(str(path.resolve()))
        count = page.evaluate("""async () => {
            const input = document.getElementById('fixture');
            await loadZip(input.files[0]);
            input.remove();
            return banks().map(b => b.questions.filter(studyEligible).length);
        }""")
        with ZipFile(path) as archive:
            questions = json.loads(archive.read('bank.json').decode('utf-8-sig'))['questions']
            assert questions and count == [len(questions)], 'Expected a single, fully reviewed bank'
            expected = {
                q['id']: [sha256(archive.read(name)).hexdigest()
                          for name in q['images'] + q['explanations']]
                for q in questions
            }
        assert len(expected) == len(questions)
        page.get_by_role('button', name='학습 시작', exact=True).click()
        page.evaluate('async () => await queue')
        rows = page.evaluate(RENDER)
        assert len(rows) == len(expected) and dict(rows) == expected, 'PNG count, order or bytes changed'
        assert not errors, errors
        return (len(questions), sum(len(v) for v in expected.values()),
                sum(q['type'] == 'choice' for q in questions),
                sum(len(q['explanations']) > 1 for q in questions))
    finally:
        context.close()


def main(folders):
    if any(not folder.is_dir() for folder in folders):
        raise ValueError('검수 ZIP이 있는 폴더를 선택하세요.')
    files = sorted({path.resolve() for folder in folders for path in folder.glob('*.zip')})
    if not files:
        raise ValueError('확인할 ZIP이 없습니다.')
    server = ThreadingHTTPServer(('127.0.0.1', 0), QuietHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f'http://127.0.0.1:{server.server_port}/'
    totals = (0, 0, 0, 0)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='chrome', headless=True)
            try:
                for i, path in enumerate(files, 1):
                    try:
                        result = check(browser, origin, path)
                    except Exception as exc:
                        raise RuntimeError(f'검수 ZIP 검사 실패 · {path.name}') from exc
                    totals = tuple(a + b for a, b in zip(totals, result))
                    if i % 10 == 0:
                        print(f'{i}/{len(files)} banks, {totals[0]} question rows', flush=True)
            finally:
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
    print('PASS banks / question rows / PNGs / choice / multipart explanations', len(files), *totals)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders', type=Path, nargs='+')
    main(parser.parse_args().folders)
