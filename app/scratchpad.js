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
  function sample(e){
   const point=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());
   const x=Math.round(point.x),y=Math.round(point.y);
   if(x<0||y<0||x>svg.viewBox.baseVal.width||y>svg.viewBox.baseVal.height)return;
   active.points.push([x,y]);
   const p=svg.createSVGPoint();
   p.x=x;p.y=y;
   active.line.points.appendItem(p);
  }
  svg.onpointerdown=e=>{
   if(active||!['pen','mouse'].includes(e.pointerType)||e.button!==0)return;
   e.preventDefault();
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
   svg.setPointerCapture(e.pointerId);
   active={id:e.pointerId,line:lineFor([]),points:[]};
   sample(e);
  };
  svg.onpointermove=e=>{
   if(active?.id!==e.pointerId)return;
   const samples=e.getCoalescedEvents?.();
   for(const event of samples?.length?samples:[e])sample(event);
  };
  svg.onpointerup=e=>{
   if(active?.id!==e.pointerId)return;
   sample(e);
   if(active.points.length){
    strokes.push(active.points);
    pages.set(id,strokes);
   }
   active=null;
   undo.disabled=!strokes.length;
  };
  svg.onlostpointercapture=svg.onpointercancel=e=>{
   if(active?.id===e.pointerId)paint();
  };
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
