'use strict';
const view=document.querySelector('#view'), statusEl=document.querySelector('#status');
const E=(tag,txt='',cls='')=>{let n=document.createElement(tag);n.textContent=txt;n.className=cls;return n};
const button=(txt,fn,cls='')=>{let n=E('button',txt,cls);n.onclick=()=>run(fn);return n};
const section=(parent,title,tag='section',cls='')=>{let n=E(tag,'',cls);parent.append(n);if(title)n.append(E('h2',title));return n};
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
const defaultSettings=()=>({layoutMode:'auto',omrOpen:null,imageFit:'fit',imageZoom:100,expZoom:100,splitView:true,splitRatio:55,autoSwitchExpTab:true,instant:'off',autoNext:false,theme:'light'});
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
const canSplit=()=>typeof innerWidth!=='undefined'&&innerWidth>=720;
const isSplitActive=()=>Boolean(uiSettings.splitView)&&canSplit();
const isFocusMode=()=>{
 if(uiSettings.layoutMode==='focus')return true;
 if(uiSettings.layoutMode==='normal')return false;
 if(typeof innerWidth==='undefined')return false;
 const coarse=typeof matchMedia==='function'&&matchMedia('(pointer: coarse)').matches;
 return innerWidth<=1024||(innerWidth<=1366&&innerHeight>=900)||coarse;
};
const isOmrOverlay=()=>true;
const isOmrOpen=()=>Boolean(uiSettings.omrOpen);
let db,records=new Map(),current=null,selected='',busy=false,scopeSel={bankId:'',roundKeys:new Set(),subjects:new Set(),expandedYears:new Set(),initialized:false},homeShown=true,bankFilter='all',bankQuery='',lastShown='',settingsOpen=false,metaOpen=false,omrPage=0,activeTab='question',savedPaneScroll={q:0,e:0};
const bankKey=b=>'b:'+JSON.stringify([b.id,b.version]), sessionKey=s=>'s:'+s.id;
const all=p=>[...records].filter(([k])=>k.startsWith(p)).map(([,v])=>v);
const banks=()=>all('b:').filter(b=>!all('b:').some(o=>o.id===b.id&&o.version>b.version));
function openDB(){return new Promise((ok,no)=>{let r=indexedDB.open('certificate-cbt',1);r.onupgradeneeded=()=>r.result.createObjectStore('items');r.onerror=()=>no(r.error);r.onsuccess=()=>{db=r.result;let c=db.transaction('items').objectStore('items').openCursor();c.onsuccess=()=>{let x=c.result;if(x){records.set(x.key,x.value);x.continue()}else ok()};c.onerror=()=>no(c.error)}})}
function commit(items){
 return new Promise((ok,no)=>{
  const t=db.transaction('items','readwrite'),store=t.objectStore('items');let conflict=false;
  for(const [key,value] of items){
   const read=store.get(key);
   read.onsuccess=()=>{
    if(conflict)return;
    if(!['active','last'].includes(key)&&!same(read.result,records.get(key))){
     conflict=true;t.abort();return
    }
    store.put(value,key)
   }
  }
  t.oncomplete=()=>{for(const [key,value] of items)records.set(key,value);ok()};
  t.onabort=()=>no(conflict?Error('다른 창에서 자료가 변경되었습니다. 새로고침 후 다시 시도하세요.'):t.error||Error('저장 취소'));
 })
}
function removeKeys(keys){
 if(!keys.length)return Promise.resolve();
 return new Promise((ok,no)=>{
  const t=db.transaction('items','readwrite'),store=t.objectStore('items');let conflict=false;
  for(const key of keys){
   const read=store.get(key);
   read.onsuccess=()=>{
    if(conflict)return;
    if(!['active','last'].includes(key)&&!same(read.result,records.get(key))){
     conflict=true;t.abort();return
    }
    store.delete(key)
   }
  }
  t.oncomplete=()=>{for(const key of keys)records.delete(key);ok()};
  t.onabort=()=>no(conflict?Error('다른 창에서 자료가 변경되었습니다. 새로고침 후 다시 시도하세요.'):t.error||Error('삭제 취소'));
 })
}
function deleteBankTransactional(bankId){
 if(!db){
  const keys=[...records.entries()].filter(([k,v])=>(k.startsWith('b:')&&v?.id===bankId)||(k.startsWith('s:')&&v?.bankId===bankId)).map(([k])=>k);
  const sIds=new Set([...records.entries()].filter(([k,v])=>k.startsWith('s:')&&v?.bankId===bankId).map(([,v])=>v.id));
  if(sIds.has(records.get('active')))keys.push('active');
  return removeKeys(keys);
 }
 return new Promise((ok,no)=>{
  const t=db.transaction('items','readwrite'),store=t.objectStore('items');
  const delKeys=[],delSessionIds=new Set();
  let activeId=null;
  const req=store.openCursor();
  req.onsuccess=()=>{
   const cur=req.result;
   if(cur){
    const k=cur.key,v=cur.value;
    if(k==='active')activeId=v;
    else if(k.startsWith('b:')&&v?.id===bankId){delKeys.push(k);cur.delete()}
    else if(k.startsWith('s:')&&v?.bankId===bankId){delKeys.push(k);delSessionIds.add(v.id);cur.delete()}
    cur.continue();
   }else{
    if(activeId&&delSessionIds.has(activeId)){delKeys.push('active');store.delete('active')}
   }
  };
  req.onerror=()=>no(req.error);
  t.oncomplete=()=>{for(const k of delKeys)records.delete(k);if(delSessionIds.has(current))current=null;ok(delKeys)};
  t.onabort=()=>no(t.error||Error('삭제 취소'));
 });
}
let queue=Promise.resolve();
function run(fn){queue=queue.then(async()=>{try{await fn()}catch(e){msg('처리 실패 · '+(e.name==='QuotaExceededError'?'저장 공간 부족':e.message))}});return queue}
const date=t=>new Date(t).toLocaleString('ko-KR');
function history(bid,qid){return all('s:').filter(s=>s.bankId===bid&&s.results[qid]).sort((a,b)=>(b.resultTimes?.[qid]||b.updated)-(a.resultTimes?.[qid]||a.updated)).map(s=>s.results[qid])}
const noteKey=(b,q)=>'n:'+JSON.stringify([b,q]);
const isBookmarked=(bid,qid,s)=>Boolean(records.get(noteKey(bid,qid))?.mark||s?.marked?.[qid]);
async function syncUnknownFlagOnGrade(bid,qid,result){
 if(result!=='정답')return;
 const k=noteKey(bid,qid),cur=records.get(k);
 if(cur?.flag)await commit([[k,{...cur,flag:false}]]);
}
async function toggleBookmark(bid,qid){
 const s=active(),k=noteKey(bid,qid),cur=records.get(k)||{};
 const next=!Boolean(cur.mark||s?.marked?.[qid]);
 const items=[[k,{...cur,mark:next}]];
 if(s){let t=structuredClone(s);t.marked[qid]=next;t.updated=Date.now();items.push([sessionKey(t),t])}
 await commit(items);
 show();
}
function kpiCard(parent,label,value){let box=E('div','','kpi');box.append(E('span',label,'kpi-label'),E('span',String(value),'kpi-value'));parent.append(box)}
function progressRow(parent,label,rightText,pct){let row=E('div','','sub-row'),head=E('div','','sub-head'),bar=E('div','','bar'),fill=E('div','','bar-fill');head.append(E('span',label),E('span',rightText));fill.style.width=Math.max(0,Math.min(100,pct))+'%';bar.append(fill);row.append(head,bar);parent.append(row)}
function syncHeaderMode(inStudy,focus=false){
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
const studySubsets=new Set();
let studyOrder='ordered';
function home(){
 homeShown=true;current=null;lastShown='';settingsOpen=false;metaOpen=false;syncHeaderMode(false,false);view.replaceChildren(E('h1','학습 서재'));
 let bs=banks();let bank=bs.find(b=>b.id===selected)||bs[0];
 let hIdx=null;
 const getHist=(bid,qid)=>hIdx?(hIdx.get(qid)?.results||[]):history(bid,qid);
 if(bank){
  const qs=bank.questions.filter(studyEligible);
  hIdx=typeof buildHistoryIndex==='function'?buildHistoryIndex(all('s:'),bank.id):null;
  const solved=qs.filter(q=>getHist(bank.id,q.id).length).length;
  const correct=qs.filter(q=>getHist(bank.id,q.id)[0]==='정답').length;
  const wrong=qs.filter(q=>getHist(bank.id,q.id)[0]==='오답').length;
  const rated=correct+wrong;
  let hero=E('div','','hero-stats');
  kpiCard(hero,'선택 문제은행',qs.length+'문항');
  kpiCard(hero,'풀이 진도',solved+' / '+qs.length+' ('+(qs.length?Math.round(100*solved/qs.length):0)+'%)');
  kpiCard(hero,'최근 정답률',rated?Math.round(100*correct/rated)+'%':'—');
  kpiCard(hero,'최근 오답',wrong+'문항');
  view.append(hero);
 }
 let grid=E('div','','grid');view.append(grid);let left=E('div'),right=E('div');grid.append(left,right);
 let list=section(left,'내 문제은행');
 if(!bank)list.append(E('p','교재에서 변환한 ZIP을 가져오거나 예제 3문항으로 시작하세요.','muted'));
 let bankList=E('div','','bank-list');
 const isPractical=b=>b.questions.some(q=>q.subject==='실기'||q.type!=='choice');
 const isWritten=b=>b.questions.every(q=>q.subject!=='실기'&&q.type==='choice');
 const renderBankList=()=>{
  const q=bankQuery.trim().toLowerCase();
  const shown=bs.filter(b=>(bankFilter==='all'||(bankFilter==='practical'?isPractical(b):isWritten(b)))&&(!q||b.title.toLowerCase().includes(q)));
  bankList.replaceChildren();
  if(!shown.length&&bs.length)bankList.append(E('p','검색 조건에 맞는 문제은행이 없습니다.','muted'));
  for(let b of shown)bankList.append(button(b.title+' · '+b.questions.filter(studyEligible).length+'문항',()=>{selected=b.id;scopeSel.initialized=false;home()},b===bank?'selected':''));
 };
 if(bs.length){
  let tb=E('div','','bank-toolbar'),pills=E('div','','bank-filter-pills');
  for(let [k,label] of [['all','전체'],['written','필기'],['practical','실기']])pills.append(button(label,()=>{bankFilter=k;home()},bankFilter===k?'selected':'ghost'));
  let bSearch=E('input');bSearch.type='search';bSearch.placeholder='문제은행 검색 (예: 2025, 2회, 실기)';bSearch.value=bankQuery;
  bSearch.oninput=()=>{bankQuery=bSearch.value;renderBankList()};
  tb.append(pills,bSearch);list.append(tb);
 }
 list.append(bankList);
 renderBankList();
 let bankActions=E('div','','bank-actions');list.append(bankActions);
 bankActions.append(button('문제은행 가져오기',()=>pick('.zip',loadZips,true),'primary'),button('예제 가져오기',async()=>loadZip(await(await fetch('sample.zip')).blob()),'ghost'));
 if(bank)bankActions.append(button('선택 문제은행 삭제',()=>deleteBank(bank),'ghost danger'));
 if(bank){
  let panel=section(left,'문제 풀이');const qs=bank.questions.filter(studyEligible);
  const tree=typeof buildTaxonomyTree==='function'?buildTaxonomyTree(bank,qs,hIdx):null;
  if(tree&&(scopeSel.bankId!==bank.id||!scopeSel.initialized)){
   scopeSel={
    bankId:bank.id,
    roundKeys:new Set(tree.years.flatMap(y=>y.rounds.map(r=>y.year+'::'+r.roundKey))),
    subjects:new Set(tree.subjects.map(s=>s.subject)),
    expandedYears:new Set(tree.years.slice(0,1).map(y=>y.year)),
    initialized:true
   };
  }
  const subsets=studySubsets;
  const getScopedResult=()=>tree
   ?filterQuestionsBySelection(qs,{roundKeys:scopeSel.roundKeys,subjects:scopeSel.subjects})
   :{questions:qs,isSingleFullSitting:false};
  let scopeSummaryEl=null,scopeKindEl=null;
  const getFilteredQuestions=(mode='study')=>{
   const scoped=getScopedResult();
   const hasChoice=qs.some(q=>q.type==='choice'&&!['none','unknown'].includes(q.answer.kind));
   const arr=scoped.questions.filter(q=>{
    if(mode==='exam'&&(hasChoice?q.type!=='choice'||['none','unknown'].includes(q.answer.kind):q.answer.kind!=='self'))return false;
    if(!subsets.size)return true;
    const latest=getHist(bank.id,q.id)[0],note=records.get(noteKey(bank.id,q.id));
    return (subsets.has('wrong')&&latest==='오답')||(subsets.has('blank')&&latest==='미응답')
     ||(subsets.has('flag')&&note?.flag===true)||(subsets.has('mark')&&note?.mark===true);
   });
   return {arr,scoped};
  };
  const updateScopeIndicators=()=>{
   if(!scopeSummaryEl&&!scopeKindEl)return;
   const {arr,scoped}=getFilteredQuestions('study');
   if(scopeSummaryEl)scopeSummaryEl.textContent='선택: '+arr.length+'문항 / 전체 '+qs.length+'문항';
   if(scopeKindEl){
    const official=scoped.isSingleFullSitting&&!subsets.size;
    scopeKindEl.textContent=official?'정규 회차 모의시험':'사용자 지정 범위';
    if(scopeKindEl.classList)scopeKindEl.classList.toggle('custom',!official);
   }
  };
  if(tree&&tree.years.length){
   let taxBox=E('div','','taxonomy-tree');
   let taxHead=E('div','','tax-header'),titleRow=E('div','','tax-title-row'),taxAct=E('div','','tax-actions');
   titleRow.append(E('span',tree.cert+' · '+tree.track,'chip'));
   scopeSummaryEl=E('span','','chip neutral');scopeSummaryEl.dataset.scopeSummary='1';
   scopeKindEl=E('span','','scope-badge');scopeKindEl.dataset.examScopeKind='1';
   titleRow.append(scopeSummaryEl,scopeKindEl);
   const selAllBtn=button('전체 선택',()=>{
    scopeSel.roundKeys=new Set(tree.years.flatMap(y=>y.rounds.map(r=>y.year+'::'+r.roundKey)));
    scopeSel.subjects=new Set(tree.subjects.map(s=>s.subject));
    home();
   },'ghost');selAllBtn.dataset.action='select-all-scopes';
   const clrAllBtn=button('선택 해제',()=>{
    scopeSel.roundKeys=new Set();
    scopeSel.subjects=new Set();
    home();
   },'ghost');clrAllBtn.dataset.action='clear-all-scopes';
   taxAct.append(selAllBtn,clrAllBtn);
   taxHead.append(titleRow,taxAct);
   taxBox.append(taxHead);
   if(tree.subjects.length>1){
    let subRow=E('div','','tax-subjects');
    for(const sub of tree.subjects){
     const activeSub=scopeSel.subjects.has(sub.subject);
     let sLbl=E('label','','tax-sub-chip'+(activeSub?' selected':''));
     let sCb=E('input');sCb.type='checkbox';sCb.checked=activeSub;sCb.dataset.taxSubject=sub.subject;
     sCb.onchange=()=>{
      if(sCb.checked)scopeSel.subjects.add(sub.subject);
      else scopeSel.subjects.delete(sub.subject);
      home();
     };
     sLbl.append(sCb,E('span',sub.subject+' ('+sub.total+')'));
     subRow.append(sLbl);
    }
    taxBox.append(subRow);
   }
   let yearsWrap=E('div','','tax-years');
   for(const y of tree.years){
    let yDet=E('details','','tax-year');
    yDet.dataset.year=y.year;
    if(scopeSel.expandedYears.has(y.year))yDet.open=true;
    yDet.ontoggle=()=>{if(yDet.open)scopeSel.expandedYears.add(y.year);else scopeSel.expandedYears.delete(y.year)};
    let ySum=E('summary');
    let yLbl=E('label','','tax-check-label');
    let yCb=E('input');yCb.type='checkbox';yCb.dataset.taxYear=y.year;
    const yRoundKeys=y.rounds.map(r=>y.year+'::'+r.roundKey);
    const yCheckedCount=yRoundKeys.filter(rk=>scopeSel.roundKeys.has(rk)).length;
    yCb.checked=yCheckedCount===yRoundKeys.length&&yRoundKeys.length>0;
    yCb.indeterminate=yCheckedCount>0&&yCheckedCount<yRoundKeys.length;
    yCb.onclick=e=>e.stopPropagation();
    yCb.onchange=()=>{
     if(yCb.checked)for(const rk of yRoundKeys)scopeSel.roundKeys.add(rk);
     else for(const rk of yRoundKeys)scopeSel.roundKeys.delete(rk);
     home();
    };
    yLbl.append(yCb,E('span',y.year+'년 ('+y.rounds.length+'회차 · '+y.total+'문항)'));
    const yPct=y.total?Math.round(100*y.solved/y.total):0;
    ySum.append(yLbl,E('span',y.solved+'/'+y.total+' ('+yPct+'%)','tax-progress'));
    yDet.append(ySum);
    let rWrap=E('div','','tax-rounds');
    for(const r of y.rounds){
     const rk=y.year+'::'+r.roundKey;
     let rDet=E('details','','tax-round');rDet.dataset.roundKey=rk;
     let rSum=E('summary');
     let rLbl=E('label','','tax-check-label');
     let rCb=E('input');rCb.type='checkbox';rCb.dataset.taxRound=rk;
     rCb.checked=scopeSel.roundKeys.has(rk);
     rCb.onclick=e=>e.stopPropagation();
     rCb.onchange=()=>{
      if(rCb.checked)scopeSel.roundKeys.add(rk);
      else scopeSel.roundKeys.delete(rk);
      home();
     };
     rLbl.append(rCb,E('span',r.label+' · '+r.total+'문항'));
     const rPct=r.total?Math.round(100*r.solved/r.total):0;
     rSum.append(rLbl,E('span',r.solved+'/'+r.total+' ('+rPct+'%)','tax-progress'));
     rDet.append(rSum);
     if(r.subjects.length>1){
      let rsWrap=E('div','','tax-round-subjects');
      for(const rs of r.subjects)rsWrap.append(E('span',rs.subject+' '+rs.solved+'/'+rs.total,'chip neutral'));
      rDet.append(rsWrap);
     }
     rWrap.append(rDet);
    }
    yDet.append(rWrap);
    yearsWrap.append(yDet);
   }
   taxBox.append(yearsWrap);
   panel.append(taxBox);
  }
  const studyOptions=E('div','','study-options');
  panel.append(studyOptions);
  const optionGroup=(key,title)=>{
   const group=E('fieldset','','option-group');
   group.dataset.optionGroup=key;
   group.append(E('legend',title));
   studyOptions.append(group);
   return group;
  };
  const addCheckbox=(group,key,value,label)=>{
   const wrapper=E('label'),input=E('input');
   input.type='checkbox';
   input.dataset[key]=value;
   wrapper.append(input,E('span',label));
   group.append(wrapper);
   return input;
  };
  const subsetGroup=optionGroup('subset','복습 범위'),subsetInputs=new Map();
  for(const [value,label] of [['all','전체'],['wrong','오답 문제'],['blank','미응답 문제'],['flag','모르는 문제'],['mark','북마크 문제']]){
   const input=addCheckbox(subsetGroup,'subset',value,label);
   subsetInputs.set(value,input);
   input.checked=value==='all'?!subsets.size:subsets.has(value);
   input.onchange=()=>{
    if(value==='all')subsets.clear();
    else if(input.checked)subsets.add(value);
    else subsets.delete(value);
    for(const [key,box] of subsetInputs)box.checked=key==='all'?!subsets.size:subsets.has(key);
    updateScopeIndicators();
   };
  }
  if(!scopeSummaryEl){
   scopeSummaryEl=E('span','','chip neutral');
   scopeSummaryEl.dataset.scopeSummary='1';
   panel.append(scopeSummaryEl);
  }
  updateScopeIndicators();
  const orderGroup=optionGroup('order','순서'),orderInputs=new Map();
  for(const [value,label] of [['ordered','원문 순서'],['random','무작위 순서'],['errors','반복 오답 우선']]){
   const input=addCheckbox(orderGroup,'order',value,label);
   orderInputs.set(value,input);
   input.checked=value===studyOrder;
   input.onchange=()=>{
    studyOrder=value;
    for(const [key,box] of orderInputs)box.checked=key===studyOrder;
   };
  }
  const instant=addCheckbox(optionGroup('instant','즉시 채점'),'instant','1','선택 즉시 정답 확인');
  instant.checked=uiSettings.instant==='on';
  instant.onchange=()=>saveSettings({instant:instant.checked?'on':'off'});
  async function start(mode){
   const {arr:picked,scoped}=getFilteredQuestions(mode);
   if(studyOrder==='random')for(let i=picked.length-1;i>0;i--){let j=Math.floor(Math.random()*(i+1));[picked[i],picked[j]]=[picked[j],picked[i]]}
   if(studyOrder==='errors'){let errors=q=>getHist(bank.id,q.id).filter(r=>r==='오답').length;picked.sort((a,b)=>errors(b)-errors(a))}
   insist(picked.length,'조건에 해당하는 사용 가능 문항이 없습니다.');
   const isOfficialSitting=mode==='exam'&&scoped.isSingleFullSitting&&!subsets.size&&picked.length===scoped.questions.length;
   const minutes=isOfficialSitting&&picked.length===80?120:Math.max(10,Math.round(picked.length*1.5));
   const subjectCounts=new Map();
   for(const q of picked)subjectCounts.set(q.subject,(subjectCounts.get(q.subject)||0)+1);
   const isVerifiedFireExam=isOfficialSitting&&tree.track==='필기'&&/소방설비기사.*전기/.test(tree.cert)
    &&picked.every(q=>q.type==='choice')&&subjectCounts.size===4&&[...subjectCounts.values()].every(n=>n===20);
   let s={id:crypto.randomUUID(),bankId:bank.id,bank:bankKey(bank),mode,scopeKind:isOfficialSitting?'official-sitting':'custom',instant:mode==='study'&&instant.checked,ids:picked.map(q=>q.id),index:0,answers:{},results:{},marked:{},done:false,updated:Date.now(),deadline:mode==='exam'?Date.now()+minutes*60000:null};
   s.rule=isVerifiedFireExam?structuredClone(examRules.find(r=>r.id==='fire-electric-written')||null):null;
   s.snapshot=Object.fromEntries(picked.map(q=>[q.id,{rev:q.rev,answer:q.answer}]));
   await commit([[sessionKey(s),s],['active',s.id]]);subsets.clear();studyOrder='ordered';current=s.id;show()}
  let cta=E('div','','cta-row');panel.append(cta);
  cta.append(button('학습 시작',()=>start('study'),'primary'),button('모의시험 시작',()=>start('exam')));
  let stat=section(right,'과목별 현황');
  for(let sub of new Set(qs.map(q=>q.subject))){let group=qs.filter(q=>q.subject===sub),doneCount=group.filter(q=>getHist(bank.id,q.id).length).length;progressRow(stat,sub,doneCount+' / '+group.length+' 풀이',group.length?100*doneCount/group.length:0)}
  stat.append(E('small','최근 오답 '+qs.filter(q=>getHist(bank.id,q.id)[0]==='오답').length+' · 북마크 '+qs.filter(q=>records.get(noteKey(bank.id,q.id))?.mark).length+' · 모르는 문제 '+qs.filter(q=>records.get(noteKey(bank.id,q.id))?.flag).length+' · 검토 대기 '+(bank.questions.length-qs.length)));
 }
 let recent=section(right,'학습 기록');
 let sessList=E('div','','session-list');recent.append(sessList);
 const sessions=all('s:').filter(s=>records.has(s.bank)).sort((a,b)=>b.updated-a.updated);
 if(!sessions.length)sessList.append(E('p','아직 학습 기록이 없습니다.','muted'));
 for(let s of sessions){sessList.append(button((s.mode==='exam'?(s.scopeKind==='official-sitting'?'정규 모의시험':'사용자 모의시험'):'학습')+' · '+(s.done?'결과':'이어하기')+' · '+date(s.updated),async()=>{await commit([['active',s.id]]);current=s.id;await clock();show()},'ghost'))}
 let backups=section(left,'백업 및 복원');
 let backupRow=E('div','','bank-actions');backups.append(backupRow);
 backupRow.append(button('학습 기록 백업',()=>backup(false),'ghost'),button('전체 백업',()=>backup(true),'ghost'),button('백업 복원',()=>pick('.json',restore),'ghost'));
 backups.append(E('p','최근 백업 파일 생성 · '+(records.get('last')?date(records.get('last')):'기록 없음'),'muted'));
}
function pick(accept,handler,multiple=false){let f=E('input');f.type='file';f.accept=accept;if(multiple)f.multiple=true;f.onchange=()=>f.files.length&&run(()=>multiple?handler([...f.files]):handler(f.files[0]));f.click()}
async function loadZip(file){let b=await readBank(file);await merge([[bankKey(b),b]]);selected=b.id;home()}
async function loadZips(files){
 let rows=[],failures=[];
 for(let file of files){
  try{
   let bank=await readBank(file);
   rows.push([bankKey(bank),bank]);
  }catch(error){
   failures.push((file.name||'ZIP')+' · '+error.message);
  }
 }
 if(rows.length&&await merge(rows)){
  selected=rows.at(-1)[1].id;
  home();
 }
 if(failures.length)msg('처리 실패 · '+failures.join(' / '));
}
async function deleteBank(bank){
 const sCount=[...records.entries()].filter(([k,v])=>k.startsWith('s:')&&v.bankId===bank.id).length;
 const promptText=sCount
  ? bank.title+' 문제은행과 관련 학습 기록 '+sCount+'건을 삭제할까요?\n이 작업은 되돌릴 수 없습니다.'
  : bank.title+' 문제은행을 삭제할까요?';
 if(!confirm(promptText))return;
 await deleteBankTransactional(bank.id);
 selected=banks()[0]?.id||'';
 scopeSel.initialized=false;
 home();
 msg(bank.title+' · 삭제 완료');
}
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
async function merge(rows){
 let add=[],conf=[],dup=0,overlapSkipped=0,pending=new Map();
 const existingBanks=banks();
 for(let [k,v] of rows){
  let existing=records.has(k)?records:pending;
  if(!existing.has(k)){
   if(k.startsWith('b:')&&typeof detectDuplicateQuestions==='function'){
    const otherBanks=[...existingBanks,...[...pending.entries()].filter(([pk])=>pk.startsWith('b:')).map(([,pv])=>pv)].filter(ob=>ob.id!==v.id);
    const dupInfo=detectDuplicateQuestions(otherBanks,v);
    if(dupInfo.isFullyCovered&&dupInfo.totalCount>0){
     overlapSkipped++;dup++;continue;
    }
   }
   pending.set(k,v);add.push([k,v]);
  }
  else if(same(existing.get(k),v))dup++;
  else conf.push([k,v]);
 }
 const describe=([k,v])=>k.startsWith('b:')?v.title+' v'+v.version:k.startsWith('s:')?(v.mode==='exam'?'모의시험 ':'학습 ')+date(v.updated):'문항 메모 '+k.slice(2);
 let summary='추가 '+add.length+' · 중복 '+dup+(overlapSkipped?'(중복 회차 '+overlapSkipped+')':'')+' · 충돌 '+conf.length;
 let details=[['추가',add],['충돌',conf]].flatMap(([label,list])=>list.slice(0,5).map(row=>label+' · '+describe(row))).join('\n');
 if(!confirm(summary+'\n'+details+'\n추가 항목을 저장할까요? 충돌 항목은 기존 값을 유지합니다.'))return;
 if(conf.some(([k])=>k.startsWith('b:')))throw Error('같은 버전의 문제은행 내용이 다릅니다. 변환기에서 버전을 올려 주세요.');
 for(let [k,v] of conf){if(!k.startsWith('b:')&&confirm(k+' 충돌 · 기존 항목을 가져온 값으로 교체할까요?'))add.push([k,v])}
 await commit(add);msg(summary+' · 처리 완료');return true
}
function download(name,blob){let a=E('a');let url=URL.createObjectURL(blob);a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),30000)}
async function backup(full){let rows=[...records].filter(([k])=>k!=='last'&&k!=='active'&&(full||!k.startsWith('b:')));let payload=JSON.stringify(rows);download('CBT-'+(full?'전체':'기록')+'-'+Date.now()+'.backup.json',new Blob([JSON.stringify({format:1,payload,sha256:await digest(new TextEncoder().encode(payload))})],{type:'application/json'}));await commit([['last',Date.now()]]);home()}
async function restore(file){
 let pack=JSON.parse(await file.text());insist(pack.format===1&&await digest(new TextEncoder().encode(pack.payload))===pack.sha256,'손상되거나 호환되지 않는 백업');let rows=JSON.parse(pack.payload),merged=new Map(records),keys=new Set();
 for(let [k,v] of rows){insist(!keys.has(k)&&/^[bsn]:/.test(k),'백업 키 오류');keys.add(k);if(k.startsWith('b:')){checkBank(v);insist(k===bankKey(v),'문제은행 ID 불일치');for(const [name,h] of Object.entries(v.hashes)){const url=v.images[name];insist(typeof url==='string'&&url.startsWith('data:image/png;base64,')&&await digest(await(await fetch(url)).arrayBuffer())===h,'백업 이미지 손상')}}merged.set(k,v)}
 for(let [k,s] of rows)if(k.startsWith('s:')){let b=merged.get(s.bank);insist(b&&s.bankId===b.id&&k===sessionKey(s)&&Array.isArray(s.ids)&&s.ids.length&&s.ids.every(id=>b.questions.some(q=>q.id===id))&&s.index>=0&&s.index<s.ids.length&&plain(s.results)&&plain(s.answers)&&plain(s.marked),'기록에 대응하는 문제은행 버전을 먼저 가져오세요.')}
 await merge(rows);home()
}
const active=()=>records.get('s:'+current);
async function change(mut){let old=active(),s=structuredClone(old);mut(s);s.updated=Date.now();s.resultTimes??={};for(let id of s.ids)if(s.results[id]!==old.results[id])s.resultTimes[id]=s.updated;await commit([[sessionKey(s),s]]);show()}
function grade(q,a){if(!auditAllowsStudy(q))return '채점 제외';if(a===undefined||a==='')return '미응답';if(a==='__unknown__')return '오답';if(q.type!=='choice'||q.answer.kind==='none')return '채점 제외';return q.answer.kind==='all'||q.answer.ids.includes(a)?'정답':'오답'}
async function finish(auto=false){let s=active();if(!s||s.done)return;
 let bank=records.get(s.bank);if(!bank){current=null;await commit([['active',null]]);home();msg('연결된 문제은행이 없어 학습 서재로 이동했습니다.');return}
 let blank=s.ids.filter(id=>s.answers[id]===undefined||s.answers[id]==='').length;if(!auto&&!confirm('미응답 '+blank+'문항 · 제출할까요?'))return;
 saveSettings({omrOpen:false});
 const newlyCorrect=[];
 await change(t=>{t.done=true;for(let id of t.ids){let q=bank.questions.find(q=>q.id===id);t.results[id]??=grade({...q,answer:t.snapshot?.[id]?.answer||q.answer},t.answers[id]);if(t.results[id]==='정답')newlyCorrect.push(id)}});
 for(const qid of newlyCorrect)await syncUnknownFlagOnGrade(bank.id,qid,'정답');
 msg(auto?'제한시간 종료 · 자동 제출':'제출 완료')}
async function clock(){let s=active();if(s&&!s.done&&s.deadline){let sec=Math.ceil((s.deadline-Date.now())/1000);if(sec<=0)await finish(true);else{let t=document.querySelector('#timer');if(t)t.textContent='남은 시간 '+Math.floor(sec/60)+'분 '+sec%60+'초'}}}
const clampZoom=v=>Math.max(40,Math.min(100,Number(v)||100));
function picture(parent,b,path,alt,zoomPct=100,groupPaths=null){
 const pct=clampZoom(zoomPct);
 let im=E('img','','question');im.src=b.images[path];im.alt=alt;im.tabIndex=0;
 im.style.width=pct+'%';
 im.style.maxWidth='100%';
 im.style.height='auto';
 const paths=Array.isArray(groupPaths)&&groupPaths.length?groupPaths:[path];
 im.onclick=()=>{
  const imgs=paths.map(p=>{
   let z=E('img');z.src=b.images[p];z.alt=alt;z.title='클릭하여 닫기';z.onclick=()=>zoom.close();
   return z;
  });
  zoomBody.replaceChildren(...imgs);
  zoomBody.scrollTop=0;
  zoom.showModal();
  const idx=paths.indexOf(path);
  if(idx>0&&typeof imgs[idx]?.scrollIntoView==='function')imgs[idx].scrollIntoView({block:'start'});
 };
 im.onkeydown=e=>{if(e.key==='Enter')im.click()};
 parent.append(im);
}
function renderStudyHeader(s,b,q,focus,omrShown,splitActive){
 const slot=document.querySelector('#studyHeaderSlot'),pfill=document.querySelector('#studyProgressFill');
 if(pfill)pfill.style.width=Math.round(100*(s.index+1)/s.ids.length)+'%';
 if(!slot)return;
 const left=E('div','','sh-left'),actions=E('div','','sh-actions');
 left.append(E('span',q.subject,'sh-subject'));
 if(!s.done&&s.deadline){let tm=E('span','','sh-timer');tm.id='timer';left.append(tm)}
 const splitBtn=button(uiSettings.splitView?'화면분할 ON':'화면분할 OFF',()=>{saveSettings({splitView:!uiSettings.splitView});show()},'sh-btn'+(splitActive?' active':''));
 splitBtn.dataset.action='toggle-split';
 const infoBtn=button('상세',()=>{metaOpen=!metaOpen;show()},'sh-btn'+(metaOpen?' active':''));
 infoBtn.dataset.action='toggle-meta';
 const setBtn=button('설정',()=>{settingsOpen=!settingsOpen;show()},'sh-btn'+(settingsOpen?' active':''));
 setBtn.dataset.action='toggle-settings';
 actions.append(splitBtn,infoBtn,setBtn);
 slot.replaceChildren(left,actions);
}
function renderSettingsPanel(s){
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
 addSeg('화면 분할',[['on','화면분할 ON'],['off','화면분할 OFF']],uiSettings.splitView?'on':'off',v=>{saveSettings({splitView:v==='on'});show()});
 const mkZoomRow=(label,key,val)=>{
  const cur=clampZoom(val);
  const zRow=E('div','','setting-row');zRow.append(E('small',label));
  const zCtl=E('div','','zoom-controls');
  const outBtn=button('−',()=>{saveSettings({[key]:clampZoom(cur-15)});show()},'ghost');outBtn.disabled=cur<=40;
  const inBtn=button('+',()=>{saveSettings({[key]:clampZoom(cur+15)});show()},'ghost');inBtn.disabled=cur>=100;
  zCtl.append(outBtn,E('span',cur>=100?'100% (최대)':cur+'%'),inBtn,button('자동맞춤',()=>{saveSettings({[key]:100});show()},'ghost'));
  zRow.append(zCtl);panel.append(zRow);
 };
 mkZoomRow('문제 이미지 확대/축소','imageZoom',uiSettings.imageZoom);
 mkZoomRow('해설 이미지 확대/축소','expZoom',uiSettings.expZoom);
 if(s.mode==='study'){
  const mkToggle=(label,checked,onChange)=>{
   const row=E('label','','setting-row-inline');
   row.append(E('span',label));
   const cb=E('input');cb.type='checkbox';cb.checked=checked;cb.onchange=()=>run(()=>onChange(cb.checked));
   row.append(cb);panel.append(row);
  };
  mkToggle('선택 즉시 채점',Boolean(s.instant),async checked=>{saveSettings({instant:checked?'on':'off'});await change(t=>{t.instant=checked})});
  mkToggle('답안 선택 후 다음 문항 자동 이동',Boolean(uiSettings.autoNext),async checked=>{saveSettings({autoNext:checked});show()});
  mkToggle('좁은 화면에서 채점 후 해설 탭 자동 전환',Boolean(uiSettings.autoSwitchExpTab),async checked=>{saveSettings({autoSwitchExpTab:checked});show()});
 }
 return panel;
}
function attachResizer(resizer,workspace){
 if(!resizer||!workspace||typeof resizer.addEventListener!=='function')return;
 const startDrag=e=>{
  e.preventDefault();
  if(resizer.classList)resizer.classList.add('dragging');
  const rect=workspace.getBoundingClientRect();
  let lastRatio=uiSettings.splitRatio||55;
  const move=ev=>{
   const cx=ev.clientX??(ev.touches?.[0]?.clientX);
   if(cx===undefined||!rect.width)return;
   lastRatio=Math.round(Math.max(30,Math.min(75,((cx-rect.left)/rect.width)*100)));
   if(workspace.style?.setProperty)workspace.style.setProperty('--split-ratio',lastRatio+'%');
  };
  const end=()=>{
   if(resizer.classList)resizer.classList.remove('dragging');
   removeEventListener('pointermove',move);removeEventListener('pointerup',end);
   removeEventListener('mousemove',move);removeEventListener('mouseup',end);
   saveSettings({splitRatio:lastRatio});
  };
  addEventListener('pointermove',move);addEventListener('pointerup',end);
  addEventListener('mousemove',move);addEventListener('mouseup',end);
 };
 resizer.addEventListener('pointerdown',startDrag);
 resizer.addEventListener('mousedown',startDrag);
}
function show(){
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
 const focus=isFocusMode(),overlayOmr=isOmrOverlay(),omrShown=isOmrOpen(),splitActive=isSplitActive();
 syncHeaderMode(true,focus);
 let id=s.ids[s.index],q=b.questions.find(x=>x.id===id),key=noteKey(b.id,id),locked=s.done||!!s.results[id],revealed=locked&&(s.done||s.mode==='study');
 if(!q){current=null;home();msg('문항 정보를 찾을 수 없어 학습 서재로 이동했습니다.');return}
 if(shouldScroll){omrPage=Math.floor(s.index/100)}
 renderStudyHeader(s,b,q,focus,omrShown,splitActive);
 view.replaceChildren();
 const nav=async i=>{await clock();await change(t=>t.index=Math.max(0,Math.min(t.ids.length-1,i)))};
 const answer=async value=>{
  await clock();const cur=active();if(!cur||cur.done||cur.results[id])return;
  const isUnknown=value==='__unknown__';
  if(isUnknown)await commit([[key,{...records.get(key),flag:true}]]);
  let graded=null;
  await change(t=>{
   t.answers[id]=value;
   if(t.mode==='study'&&t.instant&&q.type==='choice'){
    graded=grade({...q,answer:t.snapshot?.[id]?.answer||q.answer},value);
    t.results[id]=graded;
    if(!isSplitActive()&&uiSettings.autoSwitchExpTab)activeTab='explanation';
   }
  });
  if(graded==='정답')await syncUnknownFlagOnGrade(b.id,id,'정답');
  const after=active();
  if(!isUnknown&&after&&!after.done&&after.mode==='study'&&q.type==='choice'&&uiSettings.autoNext&&after.index<after.ids.length-1){
   if(!after.instant||graded==='정답')await nav(after.index+1);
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
 shell.append(tabs);

 // Split workspace
 let workspace=E('div','','split-workspace'+(splitActive?' is-split':''));
 if(workspace.style?.setProperty)workspace.style.setProperty('--split-ratio',(uiSettings.splitRatio||55)+'%');
 shell.append(workspace);

 // Left pane: Question + fixed answer bar
 let leftPane=E('div','','split-left');
 leftPane.hidden=!splitActive&&activeTab!=='question';
 let qScroll=E('div','','pane-scroll question-pane');
 let qBar=E('div','','pane-toolbar');
 qBar.append(E('span','문항 '+(s.index+1)+' / '+s.ids.length+' · 원문 '+q.number+'번'));
 const qZoomVal=clampZoom(uiSettings.imageZoom);
 let qZoom=E('div','','pane-zoom');
 const qzOut=button('−',()=>{saveSettings({imageZoom:clampZoom(qZoomVal-15)});show()},'ghost');qzOut.dataset.zoom='question-out';qzOut.disabled=qZoomVal<=40;
 const qzIn=button('+',()=>{saveSettings({imageZoom:clampZoom(qZoomVal+15)});show()},'ghost');qzIn.dataset.zoom='question-in';qzIn.disabled=qZoomVal>=100;
 qZoom.append(qzOut,E('span',qZoomVal+'%'),qzIn);
 qBar.append(qZoom);
 qScroll.append(qBar);

 let metaDetails=E('div','','study-meta-details');metaDetails.hidden=!metaOpen;
 metaDetails.append(
  E('span',b.title,'chip neutral'),
  E('span',q.year+'년 '+q.round,'chip'),
  E('span',q.subject,'chip neutral'),
  E('span','원문 '+q.number+'번 · PDF '+q.page+'쪽 · 책 '+(q.bookPage||'미확인'),'chip neutral')
 );
 qScroll.append(metaDetails);
 let stage=E('div','','question-stage fit-'+uiSettings.imageFit);qScroll.append(stage);
 for(let path of q.images)picture(stage,b,path,q.text||'문제 원본 이미지 · 확대 가능',uiSettings.imageZoom,q.images);
 leftPane.append(qScroll);

 // Answer bar fixed at bottom of left pane
 let ansBar=E('div','','pane-answer-bar');
 const needConfirm=s.mode==='study'&&!locked&&(!s.instant||q.type!=='choice');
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
  unkBtn.disabled=locked;unkBtn.dataset.option='5';buttons.append(unkBtn);
 }else{
  let entry=E('textarea');entry.placeholder='풀이 또는 답안 입력';entry.value=s.answers[id]||'';entry.disabled=locked;buttons.append(entry);
  entry.oninput=()=>{let value=entry.value;run(async()=>{let t=structuredClone(records.get(sessionKey(s)));if(t.done||t.results[id])return;t.answers[id]=value;t.updated=Date.now();await commit([[sessionKey(t),t]])})};
 }
 if(needConfirm){
  let cbtn=button(q.type==='choice'?'정답 확인':'원문 답안 확인',async()=>{
   const cur=active();
   if(q.type==='choice')insist(cur?.answers?.[id]!==undefined,'답을 먼저 선택하세요.');
   if(!isSplitActive()&&uiSettings.autoSwitchExpTab)activeTab='explanation';
   let res=null;
   await change(t=>{res=q.type==='choice'?grade({...q,answer:t.snapshot?.[id]?.answer||q.answer},t.answers[id]):'채점 제외';t.results[id]=res});
   if(res==='정답')await syncUnknownFlagOnGrade(b.id,id,'정답');
  },'primary confirm-btn');
  buttons.append(cbtn);
 }
 leftPane.append(ansBar);
 workspace.append(leftPane);

 // Resizer handle
 let resizer=E('div','','split-resizer');
 resizer.hidden=!splitActive;
 attachResizer(resizer,workspace);
 workspace.append(resizer);

 // Right pane: Grading result + Explanation + Notes
 let rightPane=E('div','','split-right');
 rightPane.hidden=!splitActive&&activeTab!=='explanation';
 let eScroll=E('div','','pane-scroll explanation-pane');
 if(s.done){
  let stat=section(eScroll,'결과 요약');
  if(s.rule){let rule=s.rule,groups=new Map();for(let qid of s.ids){let group=b.questions.find(x=>x.id===qid).subject;let v=groups.get(group)||[0,0];v[0]+=Number(s.results[qid]==='정답');v[1]++;groups.set(group,v)}
   let yes=Object.values(s.results).filter(v=>v==='정답').length;let passed=yes*100/s.ids.length>=rule.passPercent&&[...groups.values()].every(([y,n])=>100*y/n>=rule.subjectFloorPercent);
   stat.append(E('p',rule.name+' · '+yes*rule.points+'점 · 개인 설정 기준 '+(passed?'통과':'미달')))}
  for(let sub of new Set(s.ids.map(qid=>b.questions.find(x=>x.id===qid).subject))){let vals=s.ids.filter(qid=>b.questions.find(x=>x.id===qid).subject===sub).map(qid=>s.results[qid]),total=vals.filter(v=>v!=='채점 제외').length,yes=vals.filter(v=>v==='정답').length;progressRow(stat,sub,'정답 '+yes+'/'+total+' ('+(total?Math.round(100*yes/total)+'%':'—')+') · 미응답 '+vals.filter(v=>v==='미응답').length,total?100*yes/total:0)}
 }
 if(revealed){
  let resCls=s.results[id]==='정답'?'exp-box res-ok':s.results[id]==='오답'?'exp-box res-bad':'exp-box';
  let exp=section(eScroll,'','section',resCls);
  let eBar=E('div','','exp-toolbar');
  const eZoomVal=clampZoom(uiSettings.expZoom);
  let eZoom=E('div','','pane-zoom');
  const ezOut=button('−',()=>{saveSettings({expZoom:clampZoom(eZoomVal-15)});show()},'ghost');ezOut.dataset.zoom='exp-out';ezOut.disabled=eZoomVal<=40;
  const ezIn=button('+',()=>{saveSettings({expZoom:clampZoom(eZoomVal+15)});show()},'ghost');ezIn.dataset.zoom='exp-in';ezIn.disabled=eZoomVal>=100;
  eZoom.append(ezOut,E('span',eZoomVal+'%'),ezIn);
  eBar.append(eZoom);
  exp.append(eBar);
  let eStage=E('div','','exp-stage');
  for(let path of q.explanations)picture(eStage,b,path,'원문 해설',uiSettings.expZoom,q.explanations);
  exp.append(eStage);
  if(q.type!=='choice'){let srow=E('div','','self-grade-row');for(let result of ['정답','오답'])srow.append(button('자기 채점 · '+result,async()=>{await change(t=>t.results[id]=result);if(result==='정답')await syncUnknownFlagOnGrade(b.id,id,'정답')},s.results[id]===result?'selected':''));exp.append(srow)}
 }else{
  let ph=E('div','','exp-placeholder');
  ph.textContent=s.mode==='exam'?'모의시험 진행 중입니다. 제출 후 정답과 해설이 표시됩니다.':'답안을 선택하고 정답을 확인하면 이곳에 채점 결과와 해설이 표시됩니다.';
  eScroll.append(ph);
 }
 rightPane.append(eScroll);
 workspace.append(rightPane);

 // Global fixed bottom footer bar
 let footerBar=E('div','','study-footer-bar');
 let sfLeft=E('div','','sf-left'),sfRight=E('div','','sf-right');
 sfLeft.append(E('span',(s.index+1)+'/'+s.ids.length,'sf-progress'));
 const omrBtn=button('문항 선택',()=>{saveSettings({omrOpen:!omrShown});show()},'ghost');
 omrBtn.dataset.action='toggle-omr';
 sfLeft.append(omrBtn);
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
  actions.append(button(isBookmarked(b.id,id,s)?'북마크 해제':'북마크 하기',()=>toggleBookmark(b.id,id),'ghost'),button('제출하기',()=>finish(),'primary'));
  side.append(actions);
 }
 view.append(side);
 view.append(renderSettingsPanel(s));
 if(shouldScroll){
  qScroll.scrollTop=0;eScroll.scrollTop=0;
  if(typeof scrollTo==='function')scrollTo(0,0);
 }else{
  qScroll.scrollTop=savedPaneScroll.q;
  eScroll.scrollTop=savedPaneScroll.e;
 }
}
document.querySelector('#home').onclick=()=>run(async()=>{await commit([['active',null]]);home()});
document.addEventListener('keydown',e=>{if(homeShown||zoom.open||/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)||e.ctrlKey||e.altKey||e.metaKey)return;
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
  await navigator.serviceWorker.register('./sw.js');
  await navigator.serviceWorker.ready;
  badge.textContent='오프라인 앱 준비 완료';
  if(badge.dataset)badge.dataset.ready='1';
  badge.hidden=true;
 }catch{badge.textContent='오프라인 준비 실패 · 연결 후 새로고침';badge.hidden=false}
}
run(async()=>{await openDB();current=records.get('active')||null;await expireAll();if(!active())home();prepareOffline()});
