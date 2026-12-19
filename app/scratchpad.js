'use strict';

// Temporary scratch work belongs to the current study session, never to a bank.
const scratchpad=(()=>{
 let observer, session, currentKey, open=false;
 const pages=new Map();
 const ns='http://www.w3.org/2000/svg';
 function mount(pane,explanation,s,id,revealed,splitBtn){
  if(session!==s.id){pages.clear();session=s.id;currentKey=null}
  const dedicated=!explanation;
  const key=JSON.stringify([id,revealed,dedicated]);
  if(key!==currentKey){
   currentKey=key;
   open=dedicated||(!revealed&&uiSettings.scratchpad!==false);
  }
  const page=pages.get(id)||{strokes:[],cleared:null};
  pages.set(id,page);
  const bar=E('div','','scratch-tools');
  const svg=document.createElementNS(ns,'svg');
  svg.classList.add('scratch-paper');
  svg.setAttribute('aria-label','풀이 노트 · 펜슬 전용');
  svg.setAttribute('preserveAspectRatio','xMinYMin meet');
  const toggle=button('',()=>{
   open=!open;
   if(!revealed)saveSettings({scratchpad:open});
   sync();
  },'sh-btn');
  const clear=button('모두 지우기',()=>{
   if(!page.strokes.length)return;
   page.cleared=page.strokes;
   page.strokes=[];
   paint();
  },'ghost');
  const undo=button('한 획 취소',()=>{
   if(page.strokes.length)page.strokes.pop();
   else if(page.cleared){
    page.strokes=page.cleared;
    page.cleared=null;
   }
   paint();
  },'ghost');
  function updateTools(){
   clear.disabled=!page.strokes.length;
   undo.disabled=clear.disabled&&!page.cleared;
   undo.textContent=clear.disabled&&page.cleared?'지우기 취소':'한 획 취소';
  }
  if(dedicated)bar.append(E('strong','필기'));
  else splitBtn.after(toggle);
  bar.append(clear,undo);
  pane.prepend(bar);
  pane.append(svg);
  let active=null;
  undo.title='두 손가락으로 짧게 탭하면 실행 취소됩니다.';
  // Track contacts on the paper, independent of touches already resting on the screen.
  // Safari can send both event families. Completing either consumes both candidates.
  const taps=new Map();
  function contact(source,phase,id,point,time){
   if(active||stylus!==null||point.touchType==='stylus'){
    taps.clear();
    return;
   }
   let tap=taps.get(source);
   if(phase==='start'){
    if(!tap||time-tap.start>400){
     tap={start:time, fingers:new Map(), invalid:false};
     taps.set(source,tap);
    }
    if(time-tap.start>210||tap.fingers.size>=2||tap.fingers.has(id)){
     tap.invalid=true;
     return;
    }
    tap.fingers.set(id,{x:point.clientX,y:point.clientY});
   }
   const origin=tap?.fingers.get(id);
   if(!origin)return;
   if(phase==='cancel'||time-tap.start>400||
      Math.hypot(point.clientX-origin.x,point.clientY-origin.y)>18)tap.invalid=true;
   if(phase!=='end'&&phase!=='cancel')return;
   origin.up=true;
   if([...tap.fingers.values()].some(f=>!f.up))return;
   taps.delete(source);
   if(tap.invalid||tap.fingers.size!==2||undo.disabled)return;
   taps.clear();
   undo.click();
   undo.animate?.([{opacity:0.35},{opacity:1}],{duration:220});
  }
  for(const [type,phase] of Object.entries({
   pointerdown:'start',pointermove:'move',pointerup:'end',pointercancel:'cancel'
  })){
   svg.addEventListener(type,e=>{
    if(e.pointerType==='touch')contact('pointer',phase,e.pointerId,e,e.timeStamp);
   });
  }
  function lineFor(points){
   const line=document.createElementNS(ns,'polyline');
   line.setAttribute('points',points.join(' '));
   svg.append(line);
   return line;
  }
  function paint(){
   active=null;
   svg.replaceChildren();
   let width=1,height=1;
   for(const points of page.strokes){
    lineFor(points);
    for(const [x,y] of points){width=Math.max(width,x+3);height=Math.max(height,y+3)}
   }
   // Keep handwriting proportions through rotation, only scaling down when needed.
   svg.setAttribute('viewBox','0 0 '+Math.max(width,svg.clientWidth)+' '+Math.max(height,svg.clientHeight));
   updateTools();
  }
  function sync(){
   toggle.textContent=open?(revealed?'해설 보기':'노트 끄기'):'노트 켜기';
   toggle.setAttribute('aria-pressed',String(open));
   toggle.classList.toggle('active',open);
   bar.hidden=!open;
   svg.toggleAttribute('hidden',!open);
   if(!dedicated)explanation.hidden=open;
   if(open)paint();
  }
  // Store the stroke immediately. WebKit can interrupt capture before pointerup.
  function begin(e,pointerId){
   taps.clear();
   const points=[];
   active={id:pointerId,line:lineFor([]),points,inverse:svg.getScreenCTM().inverse()};
   sample(e);
  }
  function sample(e){
   const {x,y}=new DOMPoint(e.clientX,e.clientY).matrixTransform(active.inverse);
   if(x<0||y<0||x>svg.viewBox.baseVal.width||y>svg.viewBox.baseVal.height)return;
   const points=active.points;
   const last=points.at(-1);
   if(last&&last[0]===x&&last[1]===y)return;
   function append(px,py){
    points.push([px,py]);
    const p=svg.createSVGPoint();
    p.x=px;p.y=py;
    active.line.points.appendItem(p);
   }
   if(!points.length){
    page.strokes.push(points);
    updateTools();
    // A one-point polyline is invisible. Give short taps a round cap.
    append(x+0.01,y);
   }
   append(x,y);
  }
  function finish(){
   if(active&&!active.points.length)active.line.remove();
   active=null;
  }
  svg.onpointerdown=e=>{
   if(!['pen','mouse'].includes(e.pointerType)||e.button!==0)return;
   e.preventDefault();
   if(active?.id==='stylus'){
    active.id=e.pointerId;
    sample(e);
    return;
   }
   finish();
   const selection=window.getSelection();
   if(selection?.anchorNode?.parentElement?.closest('.study-footer-bar,.pane-answer-bar'))selection.removeAllRanges();
   begin(e,e.pointerId);
   if(e.isTrusted&&!svg.hasPointerCapture(e.pointerId))svg.setPointerCapture(e.pointerId);
  };
  svg.onpointermove=e=>{
   if(active?.id!==e.pointerId){
    // Recover contact after capture loss without joining separate strokes.
    if(active||e.pointerType!=='pen'||!(e.buttons&1))return;
    begin(e,e.pointerId);
   }
   for(const event of e.getCoalescedEvents?.()||[])sample(event);
   sample(e);
  };
  svg.onpointerup=e=>{
   if(active?.id!==e.pointerId)return;
   sample(e);
   finish();
  };
  svg.onlostpointercapture=svg.onpointercancel=e=>{
   if(active?.id!==e.pointerId)return;
   if(stylus!==null&&e.pointerType==='pen')active.id='stylus';
   else finish();
  };

  // WebKit can still deliver stylus touches after cancelling the pointer stream.
  // Use them only when the pointer stream is missing, never for palm contacts.
  let stylus=null;
  function touch(e){
   if(e.cancelable)e.preventDefault();

   for(const t of e.changedTouches){
    if(t.touchType!=='stylus'){
     contact('touch',e.type.slice(5),t.identifier,t,e.timeStamp);
     continue;
    }
    if(e.type==='touchstart'){
     stylus=t.identifier;
     if(!active)begin(t,'stylus');
    }else if(t.identifier===stylus){
     if(e.type==='touchmove'){
      if(!active)begin(t,'stylus');
      else if(active.id==='stylus')sample(t);
     }else if(e.type==='touchend'||e.type==='touchcancel'){
      if(active?.id==='stylus'){
       if(e.type==='touchend')sample(t);
       finish();
      }
      stylus=null;
     }
    }
   }
  }
  for(const type of ['touchstart','touchmove','touchend','touchcancel']){
   svg.addEventListener(type,touch,{passive:false});
  }
  svg.oncontextmenu=e=>e.preventDefault();
  sync();
  // Parent is attached after mount. Refit when the divider moves.
  observer?.disconnect();
  observer=new ResizeObserver(()=>{
   if(!svg.isConnected){observer.disconnect();return}
   if(open&&!active)paint();
  });
  observer.observe(svg);
 }
 return {mount};
})();
