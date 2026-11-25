"""Use an isolated browser profile for the source-reviewed compatibility ZIP."""
import base64
import argparse
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]


def main(report=None):
    sample=ROOT/'private/v3/v32-reviewed-compatibility-sample.zip'
    out=Path(report) if report else ROOT/'private/v3/v32-browser-result.json'
    if out.exists(): raise ValueError('browser report already exists')
    errors=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel='chrome',headless=True,args=['--allow-file-access-from-files'])
        try:
            context=browser.new_context();page=context.new_page()
            page.on('pageerror',lambda error: errors.append(str(error)))
            page.on('dialog',lambda dialog:dialog.accept())
            page.goto((ROOT/'app/index.html').as_uri());page.wait_for_function('!!db')
            data=base64.b64encode(sample.read_bytes()).decode()
            page.evaluate("async data=>{await loadZip(await (await fetch('data:application/zip;base64,'+data)).blob())}",data)
            page.get_by_role('button',name='학습 시작',exact=True).click()
            page.locator('img.question').first.wait_for(state='visible')
            image_loaded=page.locator('img.question').first.evaluate('(im)=>im.complete && im.naturalWidth>0')
            page.get_by_role('button',name='3번',exact=True).click()
            page.get_by_role('button',name='정답 확인',exact=True).click()
            page.get_by_role('heading',name='정답 · 정답 및 해설').wait_for()
            correct=page.evaluate("Object.values(active().results).includes('정답')")
            page.locator('img[alt="원문 해설"]').first.wait_for(state='visible')
            page.locator('img[alt="원문 해설"]').first.evaluate('(im)=>im.decode()')
            explanation_loaded=page.locator('img[alt="원문 해설"]').first.evaluate('(im)=>im.complete && im.naturalWidth>0')
            page.screenshot(path=str(out.with_suffix('.png')),full_page=True)
            for _ in range(3): page.get_by_role('button',name='다음 →',exact=True).click()
            page.get_by_role('button',name='2번',exact=True).click()
            page.get_by_role('button',name='정답 확인',exact=True).click()
            page.get_by_role('heading',name='정답 · 정답 및 해설').wait_for()
            parts=page.locator('img[alt="원문 해설"]')
            multipart=parts.count()==2
            for image in parts.all(): image.evaluate('(im)=>im.decode()')
            assert image_loaded and correct and explanation_loaded and multipart and not errors
            output=dict(result='PASS',scope='isolated headless Chrome; source-reviewed 4-item compatibility sample',
                questionImage=image_loaded,gradedCorrect=correct,explanationImage=explanation_loaded,
                multiPartExplanation=multipart,errors=errors)
            context.close()
        finally:browser.close()
    out.write_text(json.dumps(output,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps(output,ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--report')
    main(parser.parse_args().report)
