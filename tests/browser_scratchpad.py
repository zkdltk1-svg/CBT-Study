from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright, expect
import shutil

app = Path(__file__).resolve().parents[1] / "app"
handler = partial(SimpleHTTPRequestHandler, directory=str(app))
with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as pw:
    Thread(target=server.serve_forever, daemon=True).start()
    browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
    page = browser.new_page(viewport=dict(width=960, height=1280), has_touch=True)
    page.set_default_timeout(3500)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(f"http://127.0.0.1:{server.server_port}/")
    page.evaluate("async()=>{await queue; await loadZip(await (await fetch('sample.zip')).blob())}")

    def click(label):
        page.get_by_text(label, exact=True).first.click()
        page.evaluate("queue")

    def tool(label):
        page.get_by_role("button", name=label, exact=True).click()
        page.evaluate("queue")

    click("학습 시작")
    paper = page.locator(".scratch-paper")
    expect(paper).to_be_visible()
    left = page.locator(".split-left")
    right = page.locator(".split-right")
    assert right.bounding_box()["y"] > left.bounding_box()["y"] + 300
    handle = page.locator(".split-resizer").bounding_box()
    page.mouse.move(300, handle["y"] + 6)
    page.mouse.down()
    page.mouse.move(300, handle["y"] - 80)
    page.mouse.up()
    assert right.bounding_box()["y"] < handle["y"]
    box = paper.bounding_box()
    y = box["y"] + 55
    page.touchscreen.tap(100, y)
    lines = paper.locator("polyline")
    expect(lines).to_have_count(0)
    assert page.locator(".sf-progress").evaluate("el=>getComputedStyle(el).userSelect") == "none"
    # Reproduce a pointer cancellation while a Pencil and palm are on the glass.
    paper.evaluate("""svg=>{
      const {left,top}=svg.getBoundingClientRect();
      const point=x=>({clientX:left+x,clientY:top+30});
      const pointer=(type,x)=>svg.dispatchEvent(new PointerEvent(type,{
        ...point(x),pointerType:'pen',pointerId:9,buttons:1,cancelable:true
      }));
      const touch=(type,x)=>{
        const e=new Event(type,{cancelable:true});
        e.changedTouches=[{touchType:'direct',identifier:1,...point(400)},
                          {touchType:'stylus',identifier:2,...point(x)}];
        svg.dispatchEvent(e);
      };
      pointer('pointerdown',20);
      touch('touchstart',20);
      pointer('pointermove',40);
      pointer('pointercancel',40);
      touch('touchmove',80);
      touch('touchend',100);
      pointer('pointerdown',120);
      pointer('lostpointercapture',120);
    }""")
    expect(lines).to_have_count(2)
    assert 78 < lines.first.evaluate("line=>line.getBBox().width") < 82
    tool("한 획 취소")
    tool("한 획 취소")
    expect(lines).to_have_count(0)
    cdp = page.context.new_cdp_session(page)
    for event, x in [("mousePressed", 90), ("mouseMoved", 150), ("mouseReleased", 200)]:
        cdp.send("Input.dispatchMouseEvent", dict(type=event, x=x, y=y, button="left",
                 buttons=int(event != "mouseReleased"), pointerType="pen"))
    expect(lines).to_have_count(1)
    page.set_viewport_size(dict(width=1280, height=960))
    page.wait_for_timeout(300)
    assert right.bounding_box()["x"] > 300
    expect(lines).to_have_count(1)
    click("노트 끄기")
    expect(paper).to_be_hidden()
    click("노트 켜기")
    expect(lines).to_have_count(1)
    click("1번")
    expect(lines).to_have_count(1)
    click("정답 확인")
    expect(paper).to_be_hidden()
    expect(page.locator(".exp-box")).to_be_visible()
    expect(page.locator(".scratch-tools")).to_be_hidden()
    expect(page.locator('#studyHeaderSlot [data-action="toggle-split"] + button')).to_have_text("노트 켜기")
    expect(page.locator('#studyHeaderSlot [data-action="toggle-split"] + button + [data-action="peek-answer"]')).to_be_visible()
    click("노트 켜기")
    expect(lines).to_have_count(1)
    box = paper.bounding_box()
    page.mouse.click(box["x"] + 50, box["y"] + 50)
    expect(lines).to_have_count(2)
    click("모두 지우기")
    expect(lines).to_have_count(0)
    expect(page.get_by_text("모두 지우기", exact=True)).to_be_disabled()
    def gesture(count=2, move=False, hold=False):
        points = [dict(id=i, x=box["x"]+60+i*45, y=box["y"]+100) for i in range(count)]
        def send(kind, contacts):
            cdp.send("Input.dispatchTouchEvent", dict(type=kind, touchPoints=contacts))
        send("touchStart", points)
        if move:
            points[0]["x"] += 34
            send("touchMove", points)
        if hold:
            page.wait_for_timeout(500)
        send("touchEnd", [])
        page.evaluate("queue")

    gesture()
    expect(lines).to_have_count(2)
    gesture(count=1)
    gesture(count=3)
    gesture(move=True)
    gesture(hold=True)
    expect(lines).to_have_count(2)
    # Chromium sends both pointer and touch events. Only one stroke should disappear.
    gesture()
    expect(lines).to_have_count(1)
    page.mouse.click(box["x"]+50, box["y"]+70)
    # Resting hand followed by two staggered finger contacts.
    def touch(kind, ids):
        cdp.send("Input.dispatchTouchEvent", dict(type=kind, touchPoints=[
            dict(id=i, x=box["x"]+50+i*45, y=box["y"]+100) for i in ids]))
    touch("touchStart", [1])
    page.wait_for_timeout(450)
    touch("touchStart", [1, 2])
    page.wait_for_timeout(155)
    touch("touchStart", [1, 2, 3])
    touch("touchEnd", [])
    expect(lines).to_have_count(1)
    page.mouse.click(box["x"]+50, box["y"]+70)
    # Pointer-only input, including separate finger releases.
    paper.evaluate("""svg=>{
      for(const [type,id] of [['pointerdown',4],['pointerdown',5],
                            ['pointerup',4],['pointerup',5]]){
        svg.dispatchEvent(new PointerEvent(type,{pointerType:'touch',pointerId:id,
          clientX:id*50,clientY:180}));
      }
    }""")
    expect(lines).to_have_count(1)
    page.mouse.click(box["x"] + 50, box["y"] + 50)
    click("모두 지우기")
    tool("한 획 취소")
    expect(lines).to_have_count(2)
    tool("한 획 취소")
    expect(lines).to_have_count(1)
    click("해설 보기")
    click("다음 →")
    expect(paper).to_be_visible()
    click("노트 끄기")
    expect(paper).to_be_hidden()
    click("노트 켜기")
    expect(lines).to_have_count(0)
    box = paper.bounding_box()
    page.mouse.click(box["x"] + 60, box["y"] + 50)
    click("모두 지우기")
    click("← 이전")
    click("노트 켜기")
    expect(lines).to_have_count(1)
    pen = page.locator(".ink-pen").first
    tool("라이트 모드 검정 · 다크 모드 흰색")
    expect(lines.first).to_have_css("stroke","rgb(0, 0, 0)")
    assert pen.evaluate("el=>getComputedStyle(el,'::before').backgroundColor") == "rgb(0, 0, 0)"
    page.locator("#themeToggle").click()
    expect(lines.first).to_have_css("stroke","rgb(255, 255, 255)")
    assert pen.evaluate("el=>getComputedStyle(el,'::before').backgroundColor") == "rgb(255, 255, 255)"
    tool("빨강")
    box = paper.bounding_box()
    x,y = box["x"]+60,box["y"]+200
    page.mouse.move(x,y)
    page.mouse.down()
    page.mouse.move(x+180,y)
    page.mouse.up()
    expect(lines.last).to_have_css("stroke","rgb(239, 51, 78)")
    tool("지우개")
    page.mouse.move(x+90,y-30)
    page.mouse.down()
    page.mouse.move(x+90,y+30)
    page.mouse.up()
    expect(lines).to_have_count(1)
    tool("한 획 취소")
    expect(lines).to_have_count(2)
    tool("취소 되돌리기")
    expect(lines).to_have_count(1)
    tool("파랑")
    page.mouse.click(x,y)
    expect(lines.last).to_have_css("stroke","rgb(32, 137, 255)")
    expect(page.get_by_role("button",name="취소 되돌리기")).to_be_disabled()
    click("모두 지우기")
    tool("한 획 취소")
    expect(lines).to_have_count(2)
    tool("취소 되돌리기")
    expect(lines).to_have_count(0)
    page.set_viewport_size(dict(width=390,height=820))
    page.wait_for_timeout(300)
    click("화면분할 OFF")
    expect(paper).to_be_visible()
    click("손가락 필기 OFF")
    expect(page.get_by_text("손가락 필기 ON", exact=True)).to_be_visible()
    box=paper.bounding_box()
    gesture(count=1,move=True)
    expect(lines).to_have_count(1)
    assert lines.first.evaluate("line=>line.points.length")>=3
    gesture(count=1)
    expect(lines).to_have_count(2)
    gesture()
    expect(lines).to_have_count(1)
    tool("지우개")
    gesture(count=1,move=True)
    expect(lines).to_have_count(0)
    gesture()
    expect(lines).to_have_count(1)
    click("손가락 필기 ON")
    gesture(count=1,move=True)
    expect(lines).to_have_count(1)
    assert not errors, errors
    browser.close()
    server.shutdown()
