"""Check version upgrade and study-record preservation in an isolated context."""
import argparse
import base64
import json
import zipfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main(old_path, new_path, output):
    old_path, new_path, output = map(Path, (old_path, new_path, output))
    if output.exists():
        raise ValueError('output already exists')
    with zipfile.ZipFile(old_path) as z:
        old = json.loads(z.read('bank.json'))
    with zipfile.ZipFile(new_path) as z:
        new = json.loads(z.read('bank.json'))
    assert old['id'] == new['id'] and new['version'] > old['version']
    old_ids = {q['id'] for q in old['questions']}
    new_ids = [q['id'] for q in new['questions']]
    assert len(new_ids) == len(set(new_ids)) and old_ids <= set(new_ids)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome', headless=True, args=['--allow-file-access-from-files'])
        try:
            context = browser.new_context()
            page = context.new_page()
            page.on('dialog', lambda dialog: dialog.accept())
            page.on('pageerror', lambda exc: errors.append(str(exc)))
            page.goto((ROOT/'app/index.html').as_uri())
            page.wait_for_function('!!db')
            def load(path):
                encoded = base64.b64encode(path.read_bytes()).decode()
                page.evaluate("async d=>{await loadZip(await (await fetch('data:application/zip;base64,'+d)).blob())}", encoded)
            load(old_path)
            page.get_by_role('button', name='학습 시작', exact=True).click()
            page.locator('img[alt="문제 원본 이미지 · 확대 가능"]').first.wait_for(state='visible')
            before = page.evaluate("() => ({id:active().ids[active().index],bank:active().bankId})")
            page.get_by_placeholder('이 문항에 메모 남기기').fill('격리 버전 갱신 검증')
            page.wait_for_function("[...records.values()].some(v=>v?.memo==='격리 버전 갱신 검증')")
            answer = page.evaluate("active().snapshot[active().ids[active().index]].answer.ids[0]")
            page.get_by_role('button', name=f'{answer}번', exact=True).click()
            page.get_by_role('button', name='정답 확인', exact=True).click()
            page.get_by_role('heading', name='정답 · 정답 및 해설').wait_for()
            load(new_path)
            page.reload()
            page.wait_for_function("!!db && all('s:').length>0 && banks().length>0")
            state = page.evaluate("""({id,bank})=>({
                versions:all('b:').filter(b=>b.id===bank).map(b=>b.version),
                newest:banks().find(b=>b.id===bank)?.version,
                memo:[...records.values()].some(v=>v?.memo==='격리 버전 갱신 검증'),
                session:all('s:').some(s=>s.bankId===bank && s.results[id]==='정답')})""", before)
            assert state['newest'] == new['version'] and state['memo'] and state['session'] and not errors
            result = {'result':'PASS', 'oldQuestions':len(old_ids), 'newQuestions':len(new_ids),
                      'stableQuestionIds':len(old_ids), 'versions':state['versions'],
                      'latestVersionSelected':True, 'memoAndResultReloaded':True, 'errors':errors}
            context.close()
        finally:
            browser.close()
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf8')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('old')
    parser.add_argument('new')
    parser.add_argument('output')
    args=parser.parse_args()
    main(args.old,args.new,args.output)
