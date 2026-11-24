"""Actual installed Chrome; isolated Playwright context, local files only."""
from pathlib import Path
import json
import sys
import time
import base64
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tests import browser_local
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]

def main():
    result={}
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--allow-file-access-from-files'])
        try:
            context=browser.new_context()
            page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto((ROOT/'private/work/browser-check.html').as_uri()+'?v=v2-'+str(time.time_ns()))
            try:page.wait_for_function("document.title.startsWith('CBT 검증')",timeout=90000)
            except Exception as err:result['timeout']=str(err)
            result.update(title=page.title(),body=page.locator('pre').inner_text(),errors=errors)
            page.screenshot(path=str(ROOT/'private/v2/browser-regression.png'),full_page=True)
            context.close()
            context=browser.new_context();page=context.new_page();page.on('dialog',lambda dialog:dialog.accept())
            page.goto((ROOT/'app/index.html').as_uri());page.wait_for_function('!!db')
            for name in ['written','choice']:
                encoded=base64.b64encode((ROOT/f'private/v2/source-verified-{name}.zip').read_bytes()).decode()
                page.evaluate("async data=>{await loadZip(await (await fetch('data:application/zip;base64,'+data)).blob())}",encoded)
            page.get_by_role('button',name='학습 시작',exact=True).click()
            page.get_by_role('button',name='3번',exact=True).click();page.get_by_role('button',name='정답 확인',exact=True).click()
            page.get_by_role('heading',name='정답 · 정답 및 해설').wait_for()
            page.locator('img.question').first.click();assert page.locator('#zoom').evaluate('d=>d.open')
            page.locator('#zoom button').click();page.get_by_role('button',name='북마크',exact=True).click()
            page.get_by_placeholder('이 문항에 메모 남기기').fill('V2 회귀 검사 메모')
            page.wait_for_function("[...records.values()].some(v=>v?.memo==='V2 회귀 검사 메모')")
            page.locator('#home').click();page.get_by_role('button',name='V2 원본 대조 표본 · written · 1문항',exact=True).click()
            page.get_by_role('button',name='학습 시작',exact=True).click()
            page.get_by_placeholder('풀이 또는 답안 입력').fill('220V / 1.5kVA')
            page.get_by_role('button',name='원문 답안 확인',exact=True).click()
            page.get_by_role('button',name='자기 채점 · 정답',exact=True).click()
            page.wait_for_function("Object.values(active()?.results||{}).includes('정답')")
            backup=page.evaluate("async()=>{let saved;download=(n,b)=>saved=b;await backup(true);return await saved.text()}")
            context.close();context=browser.new_context();page=context.new_page();page.on('dialog',lambda dialog:dialog.accept())
            page.goto((ROOT/'app/index.html').as_uri());page.wait_for_function('!!db')
            page.evaluate("async text=>{await restore(new Blob([text],{type:'application/json'}))}",backup)
            assert page.evaluate("all('b:').length===2 && all('s:').length===2")
            assert page.evaluate("[...records.values()].some(v=>v?.memo==='V2 회귀 검사 메모' && v.mark)")
            result['sourceBanks']='PASS actual new ZIP import, choice grading, written self-grade, source zoom, bookmark, memo, full backup/restore'
            bulk=[]
            for index in (ROOT/'private/v2').glob('*/bank-index.json'):
                entries=json.loads(index.read_text(encoding='utf8'))
                if not entries:continue
                path=index.parent/'banks'/entries[0]['file']
                encoded=base64.b64encode(path.read_bytes()).decode()
                counts=page.evaluate("async data=>{let b=await readBank(await (await fetch('data:application/zip;base64,'+data)).blob());await merge([[bankKey(b),b]]);return {total:b.questions.length,ready:b.questions.filter(q=>q.status==='ready').length}}",encoded)
                assert counts['ready']==0
                bulk.append(dict(file=str(path),**counts))
            result['bulkBanks']=bulk
            context.close()
        finally:browser.close()
    (ROOT/'private/v2/browser-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(result,ensure_ascii=False))
    return '브라우저 로컬 검사 완료' not in result.get('body','')

if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception as err:
        (ROOT/'private/v2/browser-result.json').write_text(json.dumps(dict(failed=True,error=str(err)),ensure_ascii=False,indent=2),encoding='utf8')
        raise
