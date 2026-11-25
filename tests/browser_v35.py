"""Test every reviewed sample question in an isolated in-memory Chrome context."""
import base64
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]


def main(sample=None,output=None,count_expected=23):
    sample=Path(sample) if sample else ROOT/'private/v3/v35-reviewed-23-v2.zip'
    output=Path(output) if output else ROOT/'private/v3/v35-browser-result-v2.json'
    if output.exists():raise ValueError('report already exists')
    errors=[];count=0
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--allow-file-access-from-files'])
        try:
            context=browser.new_context();page=context.new_page();page.on('dialog',lambda d:d.accept())
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto((ROOT/'app/index.html').as_uri());page.wait_for_function('!!db')
            encoded=base64.b64encode(sample.read_bytes()).decode()
            page.evaluate("async data=>{await loadZip(await (await fetch('data:application/zip;base64,'+data)).blob())}",encoded)
            page.get_by_role('button',name='학습 시작',exact=True).click()
            for i in range(count_expected):
                page.locator('img[alt="문제 원본 이미지 · 확대 가능"]').first.wait_for(state='visible')
                for im in page.locator('img[alt="문제 원본 이미지 · 확대 가능"]').all():im.evaluate('(x)=>x.decode()')
                answer=page.evaluate("active().snapshot[active().ids[active().index]].answer.ids[0]")
                page.get_by_role('button',name=f'{answer}번',exact=True).click()
                page.get_by_role('button',name='정답 확인',exact=True).click()
                page.get_by_role('heading',name='정답 · 정답 및 해설').wait_for()
                assert page.evaluate("active().results[active().ids[active().index]]")=='정답'
                explanations=page.locator('img[alt="원문 해설"]');assert explanations.count()>0
                for im in explanations.all():im.evaluate('(x)=>x.decode()')
                if i==0:
                    page.get_by_placeholder('이 문항에 메모 남기기').fill('격리 검증 메모')
                    page.wait_for_function("[...records.values()].some(v=>v?.memo==='격리 검증 메모')")
                count+=1
                if i<count_expected-1:page.get_by_role('button',name='다음 →',exact=True).click()
            # Opening the database precedes asynchronous restoration of sessions.
            page.reload();page.wait_for_function("!!db && all('s:').length > 0", timeout=15000)
            retained=page.evaluate("[...records.values()].some(v=>v?.memo==='격리 검증 메모') && all('s:').length>=1")
            assert retained and not errors
            result=dict(result='PASS',questions=count,questionImagesDecoded=count,correctlyGraded=count,
                        explanationsDecoded=count,isolatedLearningRecordReload=retained,errors=errors,
                        scope='reviewed sample; all items have one question and one explanation image; not a mobile device')
            context.close()
        finally:browser.close()
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--sample');p.add_argument('--output');p.add_argument('--count',type=int,default=23)
    a=p.parse_args();main(a.sample,a.output,a.count)
