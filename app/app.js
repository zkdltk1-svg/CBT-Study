'use strict';
const view=document.querySelector('#view'), statusEl=document.querySelector('#status');
const E=(tag,txt='',cls='')=>{let n=document.createElement(tag);n.textContent=txt;n.className=cls;return n};
const button=(txt,fn,cls='')=>{let n=E('button',txt,cls);n.onclick=()=>run(fn);return n};
const section=(parent,title,tag='section',cls='')=>{let n=E(tag,'',cls);parent.append(n);if(title)n.append(E('h2',title));return n};
const answerPrompt='답을 먼저 선택하세요.';
const msg=(t,isError=false)=>{
 statusEl.textContent=t;
 if(!statusEl.classList)return;
 clearTimeout(msg._t);
 const err=isError||/^처리 실패/.test(String(t||''));
 statusEl.classList.toggle('error',err);
 statusEl.classList.toggle('show',Boolean(t));
 if(t&&!err)msg._t=setTimeout(()=>{if(statusEl.textContent===t)statusEl.classList.remove('show')},2400);
};
const SETTINGS_KEY='cbt-ui-settings-v1';
const defaultSettings=()=>({layoutMode:'auto',omrOpen:null,imageFit:'fit',imageZoom:100,expZoom:100,splitView:true,splitRatio:55,autoSwitchExpTab:true,quickStudy:false,together:false,below:false,instant:'off',autoNext:false,theme:'light'});
function loadSettings(){
 try{
  if(typeof localStorage==='undefined')return defaultSettings();
  const raw=localStorage.getItem(SETTINGS_KEY);
  return raw?{...defaultSettings(),...JSON.parse(raw)}:defaultSettings();
 }catch{return defaultSettings()}
}
let uiSettings=loadSettings();
function saveSettings(patch){
 uiSettings={...uiSettings,...patch};
 try{if(typeof localStorage!=='undefined')localStorage.setItem(SETTINGS_KEY,JSON.stringify(uiSettings))}catch{}
}
function applyTheme(){
 if(document.documentElement?.dataset)document.documentElement.dataset.theme=uiSettings.theme;
 const dark=uiSettings.theme==='dark';
 document.querySelector("meta[name='theme-color']")?.setAttribute?.('content',dark?'#0d1714':'#0f4c3a');
 const toggle=document.querySelector('#themeToggle');
 if(toggle){
  toggle.textContent=dark?'라이트':'다크';
  toggle.setAttribute?.('aria-pressed',String(dark));
 }
}
const themeToggle=document.querySelector('#themeToggle');
if(themeToggle)themeToggle.onclick=()=>{
 saveSettings({theme:uiSettings.theme==='dark'?'light':'dark'});
 applyTheme();
};
applyTheme();
const fullscreenButton=document.querySelector('#fullscreenToggle');
if(fullscreenButton&&document.documentElement){
 const root=document.documentElement;
 const inFullscreen=()=>Boolean(document.fullscreenElement||document.webkitFullscreenElement);
 const syncFullscreen=()=>{
  const enabled=inFullscreen();
  fullscreenButton.title=enabled?'전체화면 종료':'전체화면';
  fullscreenButton.setAttribute('aria-label',fullscreenButton.title);
  fullscreenButton.setAttribute('aria-pressed',String(enabled));
 };
 document.addEventListener('fullscreenchange',syncFullscreen);
 document.addEventListener('webkitfullscreenchange',syncFullscreen);
 fullscreenButton.onclick=async()=>{
  const exiting=inFullscreen();
  const toggle=exiting?(document.exitFullscreen||document.webkitExitFullscreen)
                      :(root.requestFullscreen||root.webkitRequestFullscreen);
  if(!toggle){
   alert('이 브라우저에서는 전체화면을 지원하지 않습니다. 공유 또는 브라우저 메뉴에서 홈 화면에 추가한 뒤 아이콘으로 실행하면 주소창 없이 사용할 수 있습니다.');
   return;
  }
  try{
   await toggle.call(exiting?document:root);
   syncFullscreen();
  }catch{
   alert('전체화면 전환이 차단되었습니다. 브라우저의 전체화면 권한을 확인해 주세요.');
  }
 };
}
const canSplit=()=>typeof innerWidth!=='undefined'&&innerWidth>=720;
const isSplitActive=()=>Boolean(canSplit()?uiSettings.splitView:uiSettings.narrowSplit);
const isFocusMode=()=>{
 if(uiSettings.layoutMode==='focus')return true;
 if(uiSettings.layoutMode==='normal')return false;
 if(typeof innerWidth==='undefined')return false;
 const coarse=typeof matchMedia==='function'&&matchMedia('(pointer: coarse)').matches;
 return innerWidth<=1024||(innerWidth<=1366&&innerHeight>=900)||coarse;
};
const isOmrOverlay=()=>true;
const isOmrOpen=()=>Boolean(uiSettings.omrOpen);
let db,records=new Map(),current=null,selected='',busy=false,scopeSel={bankId:'',roundKeys:new Set(),subjects:new Set(),expandedYears:new Set(),initialized:false},homeShown=true,bankFilter='all',bankQuery='',lastShown='',settingsOpen=false,omrPage=0,activeTab='question',savedPaneScroll={q:0,e:0};
let queue=Promise.resolve();
function run(fn){queue=queue.then(async()=>{try{await fn();await Promise.all(screenImages)}catch(e){msg('처리 실패 · '+(e.name==='QuotaExceededError'?'저장 공간 부족':e.message))}});return queue}
const date=t=>new Date(t).toLocaleString('ko-KR');
function kpiCard(parent,label,value){let box=E('div','','kpi');box.append(E('span',label,'kpi-label'),E('span',String(value),'kpi-value'));parent.append(box)}
function progressRow(parent,label,rightText,pct){let row=E('div','','sub-row'),head=E('div','','sub-head'),bar=E('div','','bar'),fill=E('div','','bar-fill');head.append(E('span',label),E('span',rightText));fill.style.width=Math.max(0,Math.min(100,pct))+'%';bar.append(fill);row.append(head,bar);parent.append(row)}
function syncHeaderMode(inStudy,focus=false){
 if(!inStudy&&typeof studyCalculator!=="undefined")studyCalculator.toggle(false);
 if(typeof document.body!=='undefined'&&document.body?.classList){
  document.body.classList.toggle('in-study',inStudy);
  document.body.classList.toggle('in-study-focus',inStudy&&focus);
 }
 const topbar=document.querySelector('#topbar'),homeBtn=document.querySelector('#home'),slot=document.querySelector('#studyHeaderSlot'),pbar=document.querySelector('#studyProgressBar'),off=document.querySelector('#offline');
 if(topbar?.classList)topbar.classList.toggle('study-header',inStudy);
 if(homeBtn){homeBtn.textContent=inStudy?'←':'▤　자격증 기출 CBT';if(homeBtn.setAttribute)homeBtn.setAttribute('aria-label',inStudy?'학습 서재로':'자격증 기출 CBT 홈')}
 if(slot){slot.hidden=!inStudy;if(!inStudy)slot.replaceChildren()}
 if(pbar)pbar.hidden=!inStudy;
 if(off&&inStudy)off.hidden=true;
 else if(off&&!inStudy&&off.dataset?.ready!=='1')off.hidden=false;
}
function pick(accept,handler,multiple=false){let f=E('input');f.type='file';f.accept=accept;if(multiple)f.multiple=true;f.onchange=()=>f.files.length&&run(()=>multiple?handler([...f.files]):handler(f.files[0]));f.click()}
const clampZoom=v=>Math.max(40,Math.min(100,Number(v)||100));
const fitObservers=[];
function zoomControls(key,prefix){
 const auto=uiSettings[key]==='auto';
 const group=E('div','',prefix?'pane-zoom':'zoom-controls');
 group.dataset.zoomKey=key;
 const step=delta=>{
  const current=Number(group.dataset.percent);
  saveSettings({[key]:clampZoom(current+delta)});
  show();
 };
 const minus=button('−',()=>step(-15),'ghost');
 const plus=button('+',()=>step(15),'ghost');
 const label=E('span');
 if(prefix){
  minus.dataset.zoom=prefix+'-out';
  plus.dataset.zoom=prefix+'-in';
 }
 group.append(minus,label,plus);
 group.setPercent=value=>{
  group.dataset.percent=value;
  label.textContent=auto?'자동 '+value+'%':value+'%'+(!prefix&&value===100?' (최대)':'');
  minus.disabled=value<=40;
  plus.disabled=value>=100;
 };
 group.setPercent(clampZoom(uiSettings[key]));
 if(!prefix){
  const fit=button('자동맞춤',()=>{
   const pane=view.querySelector(key==='imageZoom'?'.question-pane':'.explanation-pane');
   if(pane)pane.scrollTop=0;
   saveSettings({[key]:'auto'});
   show();
  },auto?'selected':'ghost');
  group.append(fit);
 }
 return group;
}

// Fit the complete image stack below its toolbar, including after divider drags.
function fitImages(pane,key,selector){
 if(uiSettings[key]!=='auto'||typeof ResizeObserver==='undefined')return;
 const stage=pane.querySelector(selector);
 if(!stage)return;
 const images=[...stage.querySelectorAll('img.question')];
 if(!images.length)return;
 stage.classList.add('auto-fit');
 const controls=view.querySelectorAll('[data-zoom-key="'+key+'"]');
 const fit=()=>{
  if(!stage.isConnected||!pane.clientHeight||!stage.clientWidth)return;
  if(images.some(im=>!im.naturalWidth))return;
  // An inline explanation scrolls below the question and gets its own
  // viewport of height. Never shrink it to the space left by the question.
  const origin=stage.closest('.inline-explanation')||pane;
  const top=stage.getBoundingClientRect().top-origin.getBoundingClientRect().top+
   (origin===pane?pane.scrollTop:0);
  const bottom=parseFloat(getComputedStyle(pane).paddingBottom)+
   (stage.parentElement===pane?0:parseFloat(getComputedStyle(stage.parentElement).paddingBottom));
  const gaps=parseFloat(getComputedStyle(stage).rowGap)*(images.length-1);
  const available=pane.clientHeight-top-bottom-gaps;
  // A score summary can occupy the entire first screen.
  const height=available>0?available:pane.clientHeight-bottom-gaps;
  const ratio=images.reduce((sum,im)=>sum+im.naturalHeight/im.naturalWidth,0);
  const width=Math.min(stage.clientWidth,Math.max(1,Math.floor(height/ratio)));
  for(const im of images)im.style.width=width+'px';
  for(const control of controls)control.setPercent(Math.round(width/stage.clientWidth*100));
 };
 let pending=false;
 const observer=new ResizeObserver(()=>{
  if(!stage.isConnected){observer.disconnect();return}
  if(pending)return;
  pending=true;
  requestAnimationFrame(()=>{pending=false;fit()});
 });
 observer.observe(pane);
 observer.observe(stage);
 fitObservers.push(observer);
 for(const im of images)if(!im.naturalWidth)im.addEventListener('load',fit,{once:true});
 fit();
}

const showBelow=s=>s.mode==='study'&&(uiSettings.below||(uiSettings.together&&!isSplitActive()));
function setSplit(enabled){
 const changes={[canSplit()?'splitView':'narrowSplit']:enabled};
 if(enabled&&active()?.mode==='study')Object.assign(changes,{below:false,quickStudy:false});
 saveSettings(changes);
 activeTab='question';
 show();
}
function setBelow(enabled){
 saveSettings(enabled?{below:true,quickStudy:false,together:false}:{below:false});
}
function setTogether(enabled){
 saveSettings(enabled?{together:true,below:false,quickStudy:false,splitView:true}:{together:false});
}
function setQuickStudy(enabled){
 saveSettings(enabled?{quickStudy:true,together:false,below:false}:{quickStudy:false});
}
const quickChoice=(s,q)=>s.mode==='study'&&uiSettings.quickStudy&&q.type==='choice';
function renderStudyHeader(s,b,q,focus,omrShown,splitActive){
 const slot=document.querySelector('#studyHeaderSlot'),pfill=document.querySelector('#studyProgressFill');
 if(pfill)pfill.style.width=Math.round(100*(s.index+1)/s.ids.length)+'%';
 if(!slot)return;
 const left=E('div','','sh-left'),actions=E('div','','sh-actions');
 left.append(E('span',subjectFor(q),'sh-subject'));
 if(!s.done&&s.deadline){let tm=E('span','','sh-timer');tm.id='timer';left.append(tm)}
 const splitBtn=button(splitActive?'화면분할 ON':'화면분할 OFF',()=>setSplit(!splitActive),'sh-btn'+(splitActive?' active':''));
 splitBtn.dataset.action='toggle-split';
 const setBtn=button('설정',()=>{settingsOpen=!settingsOpen;show()},'sh-btn'+(settingsOpen?' active':''));
 setBtn.dataset.action='toggle-settings';
 actions.append(splitBtn);
 if(quickChoice(s,q)){
  actions.append(button('빠른 문답 ON',()=>{saveSettings({quickStudy:false});show()},'sh-btn active'));
 }
 if(splitActive&&s.mode==='study'&&uiSettings.together){
  const visible=uiSettings.showPaper!==false;
  const toggle=button(visible?'필기창 ON':'필기창 OFF',()=>{saveSettings({showPaper:!visible});show()},'sh-btn'+(visible?' active':''));
  toggle.setAttribute('aria-pressed',String(visible));
  actions.append(toggle);
 }
 if(s.mode==='study'&&q.type==='choice'){
  const key=s.snapshot?.[q.id]?.answer||q.answer;
  const label=key.kind==='all'?'모두 정답':key.kind==='none'||!key.ids?.length?'채점 제외':'정답 '+key.ids.join(', ')+'번';
  let open=false;
  const peek=button('정답 보기',()=>{
   open=!open;
   peek.textContent=open?label:'정답 보기';
   peek.classList.toggle('active',open);
   peek.setAttribute('aria-pressed',String(open));
  },'sh-btn');
  peek.dataset.action='peek-answer';
  peek.setAttribute('aria-pressed','false');
  actions.append(peek);
 }
 const calcBtn=button('계산기',()=>studyCalculator.toggle(),'sh-btn');
 calcBtn.dataset.action='calculator';
 actions.append(calcBtn,setBtn);
 slot.replaceChildren(left,actions);
 return splitBtn;
}
function renderSettingsPanel(s,splitActive){
 const panel=E('div','','settings-panel');panel.id='studySettings';panel.hidden=!settingsOpen;
 const head=E('h3','학습 설정');
 head.append(button('닫기',()=>{settingsOpen=false;show()},'ghost'));
 panel.append(head);
 const addSeg=(label,options,currentVal,onPick)=>{
  const row=E('div','','setting-row');
  row.append(E('small',label));
  const grp=E('div','','seg-group');
  for(const [val,txt] of options){
   const btn=button(txt,()=>onPick(val),currentVal===val?'selected':'ghost');
   btn.dataset.settingValue=val;
   grp.append(btn);
  }
  row.append(grp);panel.append(row);
 };
 addSeg('화면 분할',[['on','화면분할 ON'],['off','화면분할 OFF']],splitActive?'on':'off',v=>setSplit(v==='on'));
 for(const [label,key] of [['문제 이미지 확대/축소','imageZoom'],['해설 이미지 확대/축소','expZoom']]){
  const row=E('div','','setting-row');
  row.append(E('small',label),zoomControls(key));
  panel.append(row);
 }
 if(s.mode==='study'){
  const mkToggle=(label,checked,onChange)=>{
   const row=E('label','','setting-row-inline');
   row.append(E('span',label));
   const cb=E('input');cb.type='checkbox';cb.checked=checked;cb.onchange=()=>run(()=>onChange(cb.checked));
   row.append(cb);panel.append(row);
  };
  mkToggle('빠른 문답 · 객관식 즉시 채점, 해설 숨김',Boolean(uiSettings.quickStudy),checked=>{setQuickStudy(checked);activeTab='question';show()});
  mkToggle('채점 후 문제 아래에 해설 표시',Boolean(uiSettings.below),checked=>{setBelow(checked);activeTab='question';show()});
  mkToggle('해설 같이 보기',Boolean(uiSettings.together),checked=>{setTogether(checked);activeTab='question';show()});
  if(!uiSettings.quickStudy)mkToggle('선택 즉시 채점',Boolean(s.instant),async checked=>{saveSettings({instant:checked?'on':'off'});await change(t=>{t.instant=checked})});
  if(!showBelow(s))mkToggle('답안 선택 후 다음 문항 자동 이동',Boolean(uiSettings.autoNext),async checked=>{saveSettings({autoNext:checked});show()});
  if(!uiSettings.quickStudy&&!showBelow(s))mkToggle('좁은 화면에서 채점 후 해설 탭 자동 전환',Boolean(uiSettings.autoSwitchExpTab),async checked=>{saveSettings({autoSwitchExpTab:checked});show()});
 }
 return panel;
}
function splitSizing(together){
 if(together&&uiSettings.showPaper===false)return {portrait:false,setting:'readingWidth',ratio:uiSettings.readingWidth||50};
 const portrait=typeof innerHeight!=='undefined'&&innerHeight>=innerWidth;
 const setting=together?(portrait?'togetherHeight':'stackedReadingWidth'):(portrait?'portraitRatio':'splitRatio');
 return {portrait,setting,ratio:uiSettings[setting]||(together&&!portrait?67:55)};
}
function attachResizer(resizer,workspace,together){
 if(!resizer||!workspace||typeof resizer.addEventListener!=='function')return;
 const startDrag=e=>{
  e.preventDefault();
  if(resizer.classList)resizer.classList.add('dragging');
  const rect=workspace.getBoundingClientRect();
  const {portrait,setting,ratio}=splitSizing(together);
  let lastRatio=ratio;
  const move=ev=>{
   const offset=portrait?ev.clientY-rect.top:ev.clientX-rect.left;
   const length=portrait?rect.height:rect.width;
   if(!length||!Number.isFinite(offset))return;
   lastRatio=setting==='readingWidth'?Math.round(Math.max(20,Math.min(80,offset/length*100))):Math.round(Math.max(30,Math.min(75,offset/length*100)));
   if(workspace.style?.setProperty)workspace.style.setProperty('--split-ratio',lastRatio+'%');
  };
  const end=()=>{
   if(resizer.classList)resizer.classList.remove('dragging');
   removeEventListener('pointermove',move);removeEventListener('pointerup',end);
   removeEventListener('mousemove',move);removeEventListener('mouseup',end);
   removeEventListener('pointercancel',end);
   saveSettings({[setting]:lastRatio});
  };
  addEventListener('pointercancel',end);addEventListener('pointermove',move);addEventListener('pointerup',end);
  addEventListener('mousemove',move);addEventListener('mouseup',end);
 };
 resizer.addEventListener('pointerdown',startDrag);
 resizer.addEventListener('mousedown',startDrag);
}
function show(){
 for(const observer of fitObservers.splice(0))observer.disconnect();
 let s=active();if(!s)return home();
 let b=records.get(s.bank);
 if(!b){
  current=null;
  run(async()=>{await commit([['active',null]])});
  home();
  msg('연결된 문제은행이 없어 학습 서재로 이동했습니다.');
  return;
 }
 const showKey=s.id+':'+s.index,shouldScroll=homeShown||lastShown!==showKey;
 if(!shouldScroll&&typeof document.querySelector==='function'){
  const qp=document.querySelector('.question-pane'),ep=document.querySelector('.explanation-pane');
  savedPaneScroll={q:qp?.scrollTop||0,e:ep?.scrollTop||0};
 }else{
  activeTab='question';
  savedPaneScroll={q:0,e:0};
 }
 homeShown=false;lastShown=showKey;
 const focus=isFocusMode(),overlayOmr=isOmrOverlay(),omrShown=isOmrOpen();
 syncHeaderMode(true,focus);
 let id=s.ids[s.index],q=questionIndex(b).byId.get(id),locked=s.done||!!s.results[id],revealed=locked&&(s.done||s.mode==='study');
 if(!q){current=null;home();msg('문항 정보를 찾을 수 없어 학습 서재로 이동했습니다.');return}
 const below=showBelow(s);
 const quick=quickChoice(s,q),splitActive=!below&&!quick&&isSplitActive();
 const preview=s.mode==='study'&&uiSettings.together;
 const together=splitActive&&preview;
 if(quick||below)activeTab='question';
 trackQuestion(s,id);
 beginQuestion(b,s);
 if(shouldScroll){omrPage=Math.floor(s.index/100)}
 const splitBtn=renderStudyHeader(s,b,q,focus,omrShown,splitActive);
 view.replaceChildren();
 const nav=async i=>{await clock();await change(t=>t.index=Math.max(0,Math.min(t.ids.length-1,i)))};
 const answer=async value=>{
  if(statusEl.textContent===answerPrompt)msg('');
  await clock();const cur=active();if(!cur||cur.done||cur.results[id])return;
  const isUnknown=value==='__unknown__';
  let graded=null;
  await change(t=>{
   t.answers[id]=value;
   if(t.mode==='study'&&(quick||t.instant)&&q.type==='choice'){
    graded=grade({...q,answer:t.snapshot?.[id]?.answer||q.answer},value);
    t.results[id]=graded;
    if(!below&&!quick&&!isSplitActive()&&uiSettings.autoSwitchExpTab)activeTab='explanation';
   }
  },isUnknown?id:null);
  const after=active();
  if(!below&&!isUnknown&&after&&!after.done&&after.mode==='study'&&q.type==='choice'&&uiSettings.autoNext&&after.index<after.ids.length-1){
   if((!quick&&!after.instant)||graded==='정답')await nav(after.index+1);
  }
 };

 let shell=E('div','','split-shell');view.append(shell);
 // Tab bar for narrow screen or Split OFF
 let tabs=E('div','','pane-tabs');tabs.hidden=splitActive;
 const qTabBtn=button('문제',()=>{activeTab='question';show()},activeTab==='question'?'selected':'ghost');
 qTabBtn.dataset.tab='question';
 const eTabBtn=button(revealed?'정답·해설 ('+s.results[id]+')':'정답·해설',()=>{activeTab='explanation';show()},activeTab==='explanation'?'selected':'ghost');
 eTabBtn.dataset.tab='explanation';
 tabs.append(qTabBtn,eTabBtn);
 if(!quick&&!below)shell.append(tabs);

 // Split workspace
 let workspace=E('div','','split-workspace'+(splitActive?' is-split':''));
 if(workspace.style?.setProperty)workspace.style.setProperty('--split-ratio',splitSizing(together).ratio+'%');
 shell.append(workspace);

 // Left pane: Question + fixed answer bar
 let leftPane=E('div','','split-left');
 leftPane.hidden=!splitActive&&activeTab!=='question';
 let qScroll=E('div','','pane-scroll question-pane');
 let qBar=E('div','','pane-toolbar');
 const sourceYear=normalizeYear(q.year);
 const sourceRound=normalizeRound(q.round).key.replace(/^(\d+)회$/,'$1회차');
 const originLabel=/^\d{4}$/.test(sourceYear)&&sourceRound
  ?sourceYear+'년 '+sourceRound:'원문 '+q.number+'번';
 qBar.append(E('span','문항 '+(s.index+1)+' / '+s.ids.length+' · '+originLabel));
 qBar.append(zoomControls('imageZoom','question'));
 qScroll.append(qBar);

 let stage=E('div','','question-stage fit-'+uiSettings.imageFit);qScroll.append(stage);
 for(let path of q.images)picture(stage,b,path,q.text||'문제 원본 이미지 · 확대 가능',uiSettings.imageZoom,q.images);
 leftPane.append(qScroll);

 if(!preview){
  // Answer bar fixed at bottom of left pane
  let ansBar=E('div','','pane-answer-bar');
  const needConfirm=s.mode==='study'&&!locked&&!quick&&(!s.instant||q.type!=='choice');
  let buttons=E('div','','answers'+(q.type!=='choice'?' written-mode':needConfirm?' has-confirm':''));
  ansBar.append(buttons);
  if(q.type==='choice'){
   const actual=s.snapshot?.[id]?.answer||q.answer;
   for(const opt of q.options){
    const selected=s.answers[id]===opt;
    const correct=revealed&&(actual.kind==='all'||actual.ids.includes(opt));
    const resultClass=correct?'answer-correct':revealed&&selected?'answer-wrong':'';
    const btn=button(opt+'번',()=>answer(opt),[selected?'selected':'',resultClass].filter(Boolean).join(' '));
    btn.disabled=locked;btn.dataset.option=opt;buttons.append(btn);
   }
   const unknown=s.answers[id]==='__unknown__';
   const unkBtn=button('모르는 문제',()=>answer('__unknown__'),(unknown?'selected ':'ghost ')+'unknown-btn'+(revealed&&unknown?' answer-wrong':''));
   unkBtn.disabled=locked;unkBtn.dataset.option=q.options.includes(5)?'0':'5';buttons.append(unkBtn);
  }else{
   let entry=E('textarea');entry.placeholder='풀이 또는 답안 입력';entry.value=s.answers[id]||'';entry.disabled=locked;buttons.append(entry);
   entry.oninput=()=>{let value=entry.value;run(async()=>{let t=editSession(records.get(sessionKey(s)));if(t.done||t.results[id])return;addElapsed(t);t.answers[id]=value;t.updated=Date.now();await commit([[sessionKey(t),t]])})};
  }
  if(needConfirm){
   let cbtn=button(q.type==='choice'?'정답 확인':'원문 답안 확인',async()=>{
    const cur=active();
    if(q.type==='choice'&&cur?.answers?.[id]===undefined)return msg(answerPrompt);
    if(!below&&!quick&&!isSplitActive()&&uiSettings.autoSwitchExpTab)activeTab='explanation';
    let res=null;
    await change(t=>{res=q.type==='choice'?grade({...q,answer:t.snapshot?.[id]?.answer||q.answer},t.answers[id]):'채점 제외';t.results[id]=res});
   },'primary confirm-btn');
   buttons.append(cbtn);
  }
  leftPane.append(ansBar);
 }
 const paperHidden=together&&uiSettings.showPaper===false;
 const reading=together?E('div','','study-pair'):leftPane;
 if(together)reading.append(leftPane);
 if(paperHidden){
  workspace.classList.remove('is-split');
  reading.classList.add('reading-only');
 }
 workspace.append(reading);

 // Resizer handle
 let resizer=E('div','','split-resizer');
 resizer.hidden=!splitActive;
 attachResizer(resizer,workspace,together);
 (paperHidden?reading:workspace).append(resizer);

 // Right pane: Grading result + Explanation + Notes
 let rightPane=E('div','','split-right');
 rightPane.hidden=!splitActive&&activeTab!=='explanation';
 let eScroll=E('div','',below?'inline-explanation':'pane-scroll explanation-pane');
 if(s.done)renderScore(eScroll,s,b);
 if(quick){
  if(revealed)qBar.append(E('strong',s.results[id]));
 }else if(revealed||preview){
  let resCls=s.results[id]==='정답'?'exp-box res-ok':s.results[id]==='오답'?'exp-box res-bad':'exp-box';
  let exp=section(eScroll,'','section',resCls);
  let eBar=E('div','','exp-toolbar');
  if(below&&!preview)eBar.append(E('strong','해설 · '+s.results[id]));
  if(preview)eBar.append(E('strong','해설'));
  eBar.append(zoomControls('expZoom','exp'));
  exp.append(eBar);
  let eStage=E('div','','exp-stage');
  if((preview||below)&&!q.explanations.length)eStage.append(E('p','등록된 원문 해설이 없습니다.','muted'));
  for(let path of q.explanations)picture(eStage,b,path,'원문 해설',uiSettings.expZoom,q.explanations);
  exp.append(eStage);
  if(!preview&&revealed&&q.type!=='choice'){let srow=E('div','','self-grade-row');for(let result of ['정답','오답'])srow.append(button('자기 채점 · '+result,async()=>{await change(t=>t.results[id]=result)},s.results[id]===result?'selected':''));exp.append(srow)}
  if(revealed)attemptLog(eScroll,b,s,q);
 }else if(!below){
  let ph=E('div','','exp-placeholder');
  ph.textContent=s.mode==='exam'?'모의시험 진행 중입니다. 제출 후 정답과 해설이 표시됩니다.':'답안을 선택하고 정답을 확인하면 이곳에 채점 결과와 해설이 표시됩니다.';
  eScroll.append(ph);
 }
 if(!below)rightPane.append(eScroll);
 if(below){
  if(revealed||preview)qScroll.append(eScroll);
 }else if(together){
  reading.append(rightPane);
  if(!paperHidden){
   const paper=E('div','','split-right study-paper');
   workspace.append(paper);
   scratchpad.mount(paper,null,s,id,revealed);
  }
 }else{
  if(!quick)workspace.append(rightPane);
  if(splitActive)scratchpad.mount(rightPane,eScroll,s,id,revealed,splitBtn);
 }

 // Global fixed bottom footer bar
 let footerBar=E('div','','study-footer-bar');
 let sfLeft=E('div','','sf-left'),sfRight=E('div','','sf-right');
 sfLeft.append(E('span',(s.index+1)+'/'+s.ids.length,'sf-progress'));
 const omrBtn=button('문항 선택',()=>{saveSettings({omrOpen:!omrShown});show()},'ghost');
 omrBtn.dataset.action='toggle-omr';
 sfLeft.append(omrBtn);
 omrBtn.title=preview?'문항 이동':'문항 이동 및 제출';
 if(!s.done&&!preview) {
  const submit=button('제출',()=>finish(),'ghost quick-submit');
  submit.dataset.action='quick-submit';
  sfLeft.append(submit);
 }
 const prevBtn=button('← 이전',()=>nav(s.index-1),'ghost');prevBtn.disabled=s.index===0;
 const bmActive=isBookmarked(b.id,id,s);
 const markBtn=button(bmActive?'★ 북마크':'☆ 북마크',()=>toggleBookmark(b.id,id),'ghost mark-btn'+(bmActive?' marked':''));
 markBtn.dataset.action='toggle-bookmark';
 const nextBtn=button('다음 →',()=>nav(s.index+1),'ghost');nextBtn.disabled=s.index===s.ids.length-1;
 sfRight.append(prevBtn,markBtn,nextBtn);
 footerBar.append(sfLeft,sfRight);
 shell.append(footerBar);

 // OMR Drawer (overlay, paginated for 1,680+ questions)
 if(overlayOmr&&omrShown){
  let bd=E('div','','omr-backdrop');bd.onclick=()=>{saveSettings({omrOpen:false});show()};view.append(bd);
 }
 let side=E('aside','','aside omr-drawer overlay'+(omrShown?'':' closed'));
 let omrHead=E('div','','omr-head');
 omrHead.append(E('h2','문항 이동 ('+s.ids.length+')'),button('닫기',()=>{saveSettings({omrOpen:false});show()},'ghost'));
 side.append(omrHead);
 let jumpRow=E('div','','omr-jump'),jumpInput=E('input','','omr-jump-input');
 jumpInput.type='number';jumpInput.min=1;jumpInput.max=s.ids.length;jumpInput.placeholder='문항 번호 (1~'+s.ids.length+')';
 const doJump=()=>{const n=parseInt(jumpInput.value,10);if(n>=1&&n<=s.ids.length){saveSettings({omrOpen:false});nav(n-1)}};
 jumpInput.onkeydown=e=>{if(e.key==='Enter')run(doJump)};
 jumpRow.append(jumpInput,button('이동',doJump,'ghost'));
 side.append(jumpRow);
 const pageSize=100,totalPages=Math.ceil(s.ids.length/pageSize);
 omrPage=Math.max(0,Math.min(totalPages-1,omrPage));
 if(totalPages>1){
  let pages=E('div','','omr-pages');
  for(let p=0;p<totalPages;p++){
   const start=p*pageSize+1,end=Math.min(s.ids.length,(p+1)*pageSize);
   pages.append(button(start+'~'+end,()=>{omrPage=p;show()},p===omrPage?'selected':'ghost'));
  }
  side.append(pages);
 }
 let omr=E('div','','omr-grid');side.append(omr);
 const startIdx=omrPage*pageSize,endIdx=Math.min(s.ids.length,startIdx+pageSize);
 for(let i=startIdx;i<endIdx;i++){
  const qid=s.ids[i];
  let cls=i===s.index?'selected':s.done?(s.results[qid]==='정답'?'res-ok':s.results[qid]==='오답'?'res-bad':''):(s.answers[qid]!==undefined&&s.answers[qid]!==''?'answered':'');
  omr.append(button((i+1)+(isBookmarked(b.id,qid,s)?' ⚑':'')+' '+(s.done?s.results[qid]:s.answers[qid]!==undefined?'응답':'미응답'),()=>{saveSettings({omrOpen:false});nav(i)},cls));
 }
 if(!s.done){
  let actions=E('div','','aside-actions');
  actions.append(button(isBookmarked(b.id,id,s)?'북마크 해제':'북마크 하기',()=>toggleBookmark(b.id,id),'ghost'));
  if(!preview)actions.append(button('제출하기',()=>finish(),'primary'));
  side.append(actions);
 }
 view.append(side);
 view.append(renderSettingsPanel(s,splitActive));
 fitImages(qScroll,'imageZoom','.question-stage');
 fitImages(below?qScroll:eScroll,'expZoom','.exp-stage');
 if(shouldScroll){
  qScroll.scrollTop=0;eScroll.scrollTop=0;
  if(typeof scrollTo==='function')scrollTo(0,0);
 }else{
  qScroll.scrollTop=savedPaneScroll.q;
  eScroll.scrollTop=savedPaneScroll.e;
 }
}
document.querySelector('#home').onclick=()=>run(async()=>{
 const items=[['active',null]],s=active();
 if(s?.mode==='study'&&!s.done&&s.reading!==uiSettings.together){
  const next={...s,updated:Date.now()};
  rememberStudyPosition(next);
  items.push([sessionKey(next),next]);
 }
 await commit(items);
 home();
});
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&!homeShown&&!zoom.open&&(isOmrOpen()||settingsOpen)){
  settingsOpen=false;saveSettings({omrOpen:false});show();return;
 }
 if(homeShown||zoom.open||/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)||e.ctrlKey||e.altKey||e.metaKey)return;
 if(isOmrOpen()||settingsOpen)return;
 if(/^\d$/.test(e.key))document.querySelector('[data-option="'+e.key+'"]')?.click();
 if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();run(async()=>{await clock();await change(t=>t.index=Math.max(0,Math.min(t.ids.length-1,t.index+(e.key==='ArrowRight'?1:-1))))})}});
if(typeof addEventListener==='function'){
 let resizeT;
 addEventListener('resize',()=>{clearTimeout(resizeT);resizeT=setTimeout(()=>{if(!homeShown&&active())show()},120)});
}
async function expireAll(){
 let prior=current;
 for(let s of all('s:')){
  if(!s.done&&s.deadline&&Date.now()>=s.deadline){
   if(!records.has(s.bank))continue;
   current=s.id;await finish(true);
  }
 }
 if(prior&&(!records.has('s:'+prior)||!records.has(records.get('s:'+prior)?.bank))){
  prior=null;current=null;
  if(records.get('active'))await commit([['active',null]]);
 }
 current=prior;
 if(prior)show();else home();
}
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&db)run(expireAll)});
setInterval(()=>{if(active()?.deadline&&!active().done)run(clock);else if(homeShown&&all('s:').some(s=>s.deadline&&!s.done&&s.deadline<=Date.now()))run(expireAll)},500);
async function prepareOffline(){
 const badge=document.querySelector('#offline');
 if(!('serviceWorker' in navigator)||location.protocol==='file:'){badge.textContent='오프라인 설치에는 HTTPS 또는 localhost 필요';return}
 try{
  await navigator.serviceWorker.register('./sw.js',{updateViaCache:'none'});
  await navigator.serviceWorker.ready;
  badge.textContent='오프라인 앱 준비 완료';
  if(badge.dataset)badge.dataset.ready='1';
  badge.hidden=true;
 }catch{badge.textContent='오프라인 준비 실패 · 연결 후 새로고침';badge.hidden=false}
}
run(async()=>{await openDB();current=records.get('active')||null;await expireAll();if(!active())home();prepareOffline()});
