'use strict';

// Temporary scratch work belongs to the current study session, never to a bank.
const scratchpad=(()=>{
 let observer, session, currentKey, open=false;
 let tool='auto';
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
  const page=pages.get(id)||{strokes:[],past:[],future:[]};
  pages.set(id,page);
  const bar=E('div','','scratch-tools');
  const svg=document.createElementNS(ns,'svg');
  svg.classList.add('scratch-paper');

  svg.setAttribute('preserveAspectRatio','xMinYMin meet');
  const toggle=button('',()=>{
   open=!open;
   if(!revealed)saveSettings({scratchpad:open});
   sync();
  },'sh-btn');
  // Completed strokes are immutable. History only copies references.
  function remember(){
   page.past.push(page.strokes.slice());
   if(page.past.length>100)page.past.shift();
   page.future.length=0;
  }
  function restore(from,to){
   if(!from.length)return;
   to.push(page.strokes);
   page.strokes=from.pop();
   paint();
  }
  const clear=button('모두 지우기',()=>{
   if(!page.strokes.length)return;
   remember();
   page.strokes=[];
   paint();
  },'ghost');
  function icon(label,path,action){
   const btn=button('',action,'ink-icon');
   btn.title=label;
   btn.setAttribute('aria-label',label);
   const glyph=document.createElementNS(ns,'svg');
   glyph.setAttribute('viewBox','0 0 24 24');
   const shape=document.createElementNS(ns,'path');
   shape.setAttribute('d',path);
   glyph.append(shape);
   btn.append(glyph);
   return btn;
  }
  const undo=icon('한 획 취소','M9 5 3 11l6 6M3 11h10q8 0 8 9',()=>restore(page.past,page.future));
  const redo=icon('취소 되돌리기','M15 5l6 6-6 6M21 11h-10q-8 0-8 9',()=>restore(page.future,page.past));
  const eraser=icon('지우개','M3 14 14 3l7 7-10 11H9zM8 9l7 7M10 21h11',()=>choose('erase'));
  const pens=new Map();
  function choose(value){
   tool=value;
   updateTools();
  }
  function updateTools(){
   clear.disabled=!page.strokes.length;
   undo.disabled=!page.past.length;
   redo.disabled=!page.future.length;
   for(const [value,btn] of pens)btn.setAttribute('aria-pressed',String(tool===value));
   eraser.setAttribute('aria-pressed',String(tool==='erase'));
  }
  if(dedicated)bar.append(E('strong','필기'));
  else splitBtn.after(toggle);
  for(const [value,label] of [['auto','라이트 모드 검정 · 다크 모드 흰색'],['#ef334e','빨강'],['#2089ff','파랑'],['#0abb62','초록'],['#ffcf00','노랑']]){
   const pen=button('',()=>choose(value),'ink-pen');
   pen.title=label;
   pen.setAttribute('aria-label',label);
   pen.style.setProperty('--pen',value==='auto'?'var(--auto-pen)':value);
   pens.set(value,pen);
   bar.append(pen);
  }
  const fingerButton=button('',()=>{
   saveSettings({fingerInk:!uiSettings.fingerInk});
   syncInput();
  },'ghost');
  function syncInput(){
   const enabled=!!uiSettings.fingerInk;
   fingerButton.textContent=enabled?'손가락 필기 ON':'손가락 필기 OFF';
   fingerButton.setAttribute('aria-pressed',String(enabled));
   svg.setAttribute('aria-label',enabled?'풀이 노트 · 손가락 및 펜':'풀이 노트 · 펜 전용');
  }
  syncInput();
  bar.append(eraser,clear,undo,redo,fingerButton);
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
  function lineFor({points,color}){
   const line=document.createElementNS(ns,'polyline');
   line.setAttribute('points',points.join(' '));
   if(color==='auto')line.classList.add('auto-ink');
   else line.style.stroke=color;
   svg.append(line);
   return line;
  }
  function paint(){
   active=null;
   svg.replaceChildren();
   let width=1,height=1;
   for(const stroke of page.strokes){
    const {points}=stroke;
    lineFor(stroke);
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
   const stroke={points:[],color:tool};
   active={id:pointerId,stroke,line:tool==='erase'?null:lineFor(stroke),inverse:svg.getScreenCTM().inverse()};
   sample(e);
  }
  // Erase whole strokes, grouping one continuous drag into one undo.
  function erase(x,y){
   const radius=9*active.inverse.a;
   const [sx,sy]=active.last||[x,y];
   active.last=[x,y];
   const steps=Math.max(1,Math.ceil(Math.hypot(x-sx,y-sy)/radius));
   for(let i=page.strokes.length-1;i>=0;i--){
    const {points}=page.strokes[i];
    const hit=points.some(([ax,ay],j)=>{
     if(!j)return false;
     const [bx,by]=points[j-1],dx=bx-ax,dy=by-ay;
     if(Math.max(ax,bx)+radius<Math.min(x,sx)||Math.min(ax,bx)-radius>Math.max(x,sx)||
        Math.max(ay,by)+radius<Math.min(y,sy)||Math.min(ay,by)-radius>Math.max(y,sy))return false;
     for(let k=1;k<=steps;k++){
      const u=sx+(x-sx)*k/steps-ax,v=sy+(y-sy)*k/steps-ay;
      const t=Math.max(0,Math.min(1,(u*dx+v*dy)/(dx*dx+dy*dy||1)));
      if(Math.hypot(u-t*dx,v-t*dy)<=radius)return true;
     }
     return false;
    });
    if(!hit)continue;
    if(!active.changed){remember();active.changed=true}
    page.strokes.splice(i,1);
    svg.children[i].remove();
    updateTools();
   }
  }
  function sample(e){
   const {x,y}=new DOMPoint(e.clientX,e.clientY).matrixTransform(active.inverse);
   if(x<0||y<0||x>svg.viewBox.baseVal.width||y>svg.viewBox.baseVal.height)return;
   if(!active.line)return erase(x,y);
   const points=active.stroke.points;
   const last=points.at(-1);
   if(last&&last[0]===x&&last[1]===y)return;
   function append(px,py){
    points.push([px,py]);
    const p=svg.createSVGPoint();
    p.x=px;p.y=py;
    active.line.points.appendItem(p);
   }
   if(!points.length){
    remember();
    page.strokes.push(active.stroke);
    updateTools();
    // A one-point polyline is invisible. Give short taps a round cap.
    append(x+0.01,y);
   }
   append(x,y);
  }
  function finish(){
   if(active?.line&&!active.stroke.points.length)active.line.remove();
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
  // Touch Events handle finger ink. Delay a dot until release so a second
  // finger can turn the pending tap into undo without changing the drawing.
  let pendingFinger=null;
  function finger(e,t){
   if(!uiSettings.fingerInk||stylus!==null)return;
   if(e.type==='touchstart'){
    if(e.touches.length!==1||active){
     pendingFinger=null;
     if(active?.id==='finger')finish();
     return;
    }
    pendingFinger={id:t.identifier,clientX:t.clientX,clientY:t.clientY};
    return;
   }
   if(pendingFinger?.id!==t.identifier)return;
   if(e.type==='touchcancel'||(active&&active.id!=='finger')){
    pendingFinger=null;
    if(active?.id==='finger')finish();
    return;
   }
   if(!active){
    if(e.type==='touchmove'&&Math.hypot(t.clientX-pendingFinger.clientX,t.clientY-pendingFinger.clientY)<3)return;
    begin(pendingFinger,'finger');
   }
   sample(t);
   if(e.type==='touchend'){
    finish();
    pendingFinger=null;
   }
  }
  function touch(e){
   if(e.cancelable)e.preventDefault();

   for(const t of e.changedTouches){
    if(t.touchType!=='stylus'){
     contact('touch',e.type.slice(5),t.identifier,t,e.timeStamp);
     finger(e,t);
     continue;
    }
    if(e.type==='touchstart'){
     pendingFinger=null;
     if(active?.id==='finger')finish();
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
