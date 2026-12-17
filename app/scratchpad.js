'use strict';

// Temporary scratch work belongs to the current study session, never to a bank.
const scratchpad=(()=>{
 let observer, session, currentKey, open=false, erasing=false;
 const pages=new Map();
 const ns='http://www.w3.org/2000/svg';
 function mount(pane,explanation,s,id,revealed){
  if(session!==s.id){pages.clear();session=s.id;currentKey=null}
  const key=JSON.stringify([id,revealed]);
  if(key!==currentKey){
   currentKey=key;
   open=!revealed&&uiSettings.scratchpad!==false;
   erasing=false;
  }
  const strokes=pages.get(id)||[];
  pages.set(id,strokes);
  const bar=E('div','','scratch-tools');
  const svg=document.createElementNS(ns,'svg');
  svg.classList.add('scratch-paper');
  svg.setAttribute('aria-label','풀이 노트 · 펜슬 전용');
  svg.setAttribute('preserveAspectRatio','xMinYMin meet');
  const toggle=button('',()=>{
   open=!open;
   if(!revealed)saveSettings({scratchpad:open});
   sync();
  },'ghost');
  const pen=button('펜슬',()=>{erasing=false;sync()},'ghost');
  const erase=button('지우개',()=>{erasing=true;sync()},'ghost');
  const undo=button('한 획 취소',()=>{strokes.pop();paint()},'ghost');
  bar.append(toggle,pen,erase,undo);
  pane.prepend(bar);
  pane.append(svg);
  let active=null;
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
   for(const points of strokes){
    lineFor(points);
    for(const [x,y] of points){width=Math.max(width,x+3);height=Math.max(height,y+3)}
   }
   // Keep handwriting proportions through rotation, only scaling down when needed.
   svg.setAttribute('viewBox','0 0 '+Math.max(width,svg.clientWidth)+' '+Math.max(height,svg.clientHeight));
   undo.disabled=!strokes.length;
  }
  function sync(){
   toggle.textContent=open?(revealed?'해설 보기':'노트 끄기'):'노트 켜기';
   toggle.setAttribute('aria-pressed',String(open));
   for(const el of [pen,erase,undo,svg])el.toggleAttribute('hidden',!open);
   explanation.hidden=open;
   pen.setAttribute('aria-pressed',String(!erasing));
   erase.setAttribute('aria-pressed',String(erasing));
   if(open)paint();
  }
  // Store the stroke immediately. WebKit can interrupt capture before pointerup.
  function begin(e,pointerId){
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
    strokes.push(points);
    undo.disabled=false;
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
   if(erasing){
    // Allow a 10 CSS pixel margin around thin strokes, including single dots.
    const matrix=svg.getScreenCTM();
    const point=new DOMPoint(e.clientX,e.clientY).matrixTransform(matrix.inverse());
    const index=strokes.findLastIndex(points=>points.some(([x,y],i)=>{
     const [a,b]=points[i-1]||points[i];
     const dx=x-a,dy=y-b;
     const t=Math.max(0,Math.min(1,((point.x-a)*dx+(point.y-b)*dy)/(dx*dx+dy*dy||1)));
     return Math.hypot(point.x-a-t*dx,point.y-b-t*dy)*matrix.a<=10;
    }));
    if(index>=0){strokes.splice(index,1);paint()}
    return;
   }
   begin(e,e.pointerId);
   if(e.isTrusted&&!svg.hasPointerCapture(e.pointerId))svg.setPointerCapture(e.pointerId);
  };
  svg.onpointermove=e=>{
   if(active?.id!==e.pointerId){
    // Recover contact after capture loss without joining separate strokes.
    if(active||erasing||e.pointerType!=='pen'||!(e.buttons&1))return;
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
    if(t.touchType!=='stylus')continue;
    if(e.type==='touchstart'){
     stylus=t.identifier;
     if(!active&&!erasing)begin(t,'stylus');
    }else if(t.identifier===stylus){
     if(e.type==='touchmove'&&!erasing){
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
