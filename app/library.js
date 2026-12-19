'use strict';

const studySubsets=new Set();
let studyOrder='ordered';
function home(){
 attention=null;
 releaseImages();
 homeShown=true;current=null;lastShown='';settingsOpen=false;syncHeaderMode(false,false);view.replaceChildren(E('h1','학습 서재'));
 let beginDaily,plan;
 let bs=banks();let bank=bs.find(b=>b.id===selected)||bs[0];
 const hIdx = bank ? historyFor(bank) : new Map();
 if(bank){
  const qs=bank.questions.filter(studyEligible);
  const solved=qs.filter(q=>hIdx.get(q.id)?.attempts).length;
  const correct=qs.filter(q=>hIdx.get(q.id)?.latest==='정답').length;
  const wrong=qs.filter(q=>hIdx.get(q.id)?.latest==='오답').length;
  const rated=correct+wrong;
  let hero=E('div','','hero-stats');
  kpiCard(hero,'선택 문제은행',qs.length+'문항');
  kpiCard(hero,'풀이 진도',solved+' / '+qs.length+' ('+(qs.length?Math.round(100*solved/qs.length):0)+'%)');
  kpiCard(hero,'최근 정답률',rated?Math.round(100*correct/rated)+'%':'—');
  kpiCard(hero,'최근 오답',wrong+'문항');
  plan=learningSummary(bank,qs,hIdx,studyDay(),uiSettings.pace);
  view.append(recommendationHeader(bank,plan,picked=>beginDaily(picked)),hero);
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
 const covered=catalogue(records).covered;
 if(covered.length) {
  const details=E('details','','versions');
  details.append(E('summary','전권에 포함된 회차 · '+covered.length+'개'));
  details.append(E('p','회차별 원본과 기록은 보관 중입니다. 같은 문항의 진도와 북마크는 전권에서도 볼 수 있습니다.','muted'));
  for(const item of covered)details.append(E('p',item.bank.title+' · '+item.bank.questions.length+'문항'));
  list.append(details);
 }
 renderBankList();
 let bankActions=E('div','','bank-actions');list.append(bankActions);
 bankActions.append(button('문제은행 가져오기',()=>pick('.zip',loadZips,true),'primary'),button('예제 가져오기',async()=>loadZip(await(await fetch('sample.zip')).blob()),'ghost'));
 if(bank)bankActions.append(button('선택 문제은행 삭제',()=>deleteBank(bank),'ghost danger'));
 if(bank){
  const qs=bank.questions.filter(studyEligible);
  const tree=typeof buildTaxonomyTree==='function'?buildTaxonomyTree(bank,qs,hIdx):null;
  const allRounds=()=>new Set(tree.years.flatMap(y=>y.rounds.map(r=>y.year+'::'+r.roundKey)));
  const allSubjects=()=>new Set(tree.subjects.map(s=>s.subject));
  if(tree)renderMixed(left,tree,qs,start);
  let panel=section(left,'문제 풀이');panel.id='scope-panel';
  if(tree&&(scopeSel.bankId!==bank.id||!scopeSel.initialized)){
   scopeSel={
    bankId:bank.id,
    roundKeys:allRounds(),
    subjects:allSubjects(),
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
   const hasChoice=scoped.questions.some(q=>q.type==='choice'&&!['none','unknown'].includes(q.answer.kind));
   const arr=scoped.questions.filter(q=>{
    if(mode==='exam'&&(hasChoice?q.type!=='choice'||['none','unknown'].includes(q.answer.kind):q.answer.kind!=='self'))return false;
    if(!subsets.size)return true;
    const latest=hIdx.get(q.id)?.latest,note=linkedNote(bank.id,q.id);
    const status=plan.schedule.get(q.id);
    return (subsets.has('due')&&status.ready)||(subsets.has('new')&&status.unseen)
     ||(subsets.has('repeat')&&status.repeat)||(subsets.has('unsure')&&status.unsure)
     ||(subsets.has('memo')&&status.memo)||(subsets.has('wrong')&&latest==='오답')||(subsets.has('blank')&&hIdx.get(q.id)?.latestSubmission==='미응답')
     ||(subsets.has('flag')&&note?.flag===true)||(subsets.has('mark')&&note?.mark===true);
   });
   return {arr,scoped};
  };
  const updateScopeIndicators=()=>{
   if(!scopeSummaryEl&&!scopeKindEl)return;
   const {arr,scoped}=getFilteredQuestions('study');
   if(scopeSummaryEl)scopeSummaryEl.textContent='선택: '+arr.length+'문항 / 전체 '+qs.length+'문항';
   if(scopeKindEl){
    const official=scoped.isSingleFullSitting&&!subsets.size&&/^\d{4}$/.test(normalizeYear(arr[0]?.year));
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
    scopeSel.roundKeys=allRounds();
    scopeSel.subjects=allSubjects();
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
      if(sCb.checked){
       if(!scopeSel.roundKeys.size)scopeSel.roundKeys=allRounds();
       scopeSel.subjects.add(sub.subject);
      }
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
     if(yCb.checked&&!scopeSel.subjects.size)scopeSel.subjects=allSubjects();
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
      if(rCb.checked&&!scopeSel.subjects.size)scopeSel.subjects=allSubjects();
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
  for(const [value,label] of [['all','전체'],['wrong','오답 문제'],['blank','미응답 문제'],['flag','모르는 문제'],['mark','북마크 문제'],['due','오늘 복습'],['new','미풀이'],['repeat','반복 오답'],['unsure','확신 낮음'],['memo','메모 있음']]){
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
  const gradingGroup=optionGroup('instant','채점 방식');
  const instant=addCheckbox(gradingGroup,'instant','1','선택 즉시 정답 확인');
  const quick=addCheckbox(gradingGroup,'quick','1','빠른 문답 (객관식 · 해설 없이 즉시 채점)');
  const together=addCheckbox(gradingGroup,'together','1','해설 같이 보기');
  const below=addCheckbox(gradingGroup,'below','1','채점 후 문제 아래에 해설 표시');
  const syncGrading=()=>{
   quick.checked=Boolean(uiSettings.quickStudy);
   together.checked=Boolean(uiSettings.together);
   below.checked=Boolean(uiSettings.below);
   instant.disabled=quick.checked;
   instant.checked=quick.checked||uiSettings.instant==='on';
  };
  quick.onchange=()=>{setQuickStudy(quick.checked);syncGrading()};
  together.onchange=()=>{setTogether(together.checked);syncGrading()};
  below.onchange=()=>{setBelow(below.checked);syncGrading()};
  syncGrading();
  instant.onchange=()=>saveSettings({instant:instant.checked?'on':'off'});
  async function start(mode,suggested=null,mixed=false){
   const {arr:picked,scoped}=suggested?{arr:[...suggested],scoped:{isSingleFullSitting:false}}:getFilteredQuestions(mode);
   if(!suggested&&studyOrder==='random')for(let i=picked.length-1;i>0;i--){let j=Math.floor(Math.random()*(i+1));[picked[i],picked[j]]=[picked[j],picked[i]]}
   if(!suggested&&studyOrder==='errors'){const errors=q=>hIdx.get(q.id)?.wrongCount||0;picked.sort((a,b)=>errors(b)-errors(a))}
   insist(picked.length,'조건에 해당하는 사용 가능 문항이 없습니다.');
   const isOfficialSitting=mode==='exam'&&scoped.isSingleFullSitting&&!subsets.size&&/^\d{4}$/.test(normalizeYear(picked[0]?.year))&&picked.length===scoped.questions.length;
   const minutes=isOfficialSitting&&picked.length===80?120:Math.max(10,Math.round(picked.length*1.5));
   const subjectCounts=new Map();
   for(const q of picked)subjectCounts.set(subjectFor(q),(subjectCounts.get(subjectFor(q))||0)+1);
   const isVerifiedFireExam=isOfficialSitting&&tree.track==='필기'&&/소방설비기사.*전기/.test(tree.cert)
    &&picked.every(q=>q.type==='choice')&&subjectCounts.size===4&&[...subjectCounts.values()].every(n=>n===20);
   let s={id:crypto.randomUUID(),bankId:bank.id,bank:bankKey(bank),mode,scopeKind:isOfficialSitting?'official-sitting':'custom',instant:mode==='study'&&uiSettings.instant==='on',ids:picked.map(q=>q.id),index:0,answers:{},results:{},marked:{},done:false,updated:Date.now(),deadline:mode==='exam'?Date.now()+minutes*60000:null};
   s.mixed=mixed;
   rememberStudyPosition(s);
   s.rule=isVerifiedFireExam?structuredClone(examRules.find(r=>r.id==='fire-electric-written')||null):null;
   s.snapshot=Object.fromEntries(picked.map(q=>[q.id,{rev:q.rev,answer:q.answer}]));
   await commit([[sessionKey(s),s],['active',s.id]]);subsets.clear();studyOrder='ordered';current=s.id;show()}
  beginDaily=picked=>start('study',picked);
  let cta=E('div','','cta-row');panel.append(cta);
  cta.append(button('학습 시작',()=>start('study'),'primary'),button('모의시험 시작',()=>start('exam')));
  reviewTools(right,plan,beginDaily);
  let stat=section(right,'과목별 현황');
  for(const {name,total,solved,yes} of plan.subjects.values()){
   const rate=solved?Math.round(100*yes/solved)+'%':'—';
   progressRow(stat,name,solved+' / '+total+' 풀이 · '+rate,total?100*solved/total:0);
  }
  stat.append(E('small','최근 오답 '+plan.wrong.length+' · 북마크 '+qs.filter(q=>plan.schedule.get(q.id).bookmark).length+' · 모르는 문제 '+plan.flagged.length+' · 검토 대기 '+(bank.questions.length-qs.length)));
 }
 let recent=section(right,'학습 기록');
 let sessList=E('div','','session-list');recent.append(sessList);
 const missing=findOrphanedSessions(records);
 if(missing.length)recent.append(E('p','연결할 문제은행이 없는 기록 '+missing.length+'건 · 이전에 사용하던 동일 버전의 ZIP 또는 전체 백업을 가져오면 복구됩니다.','notice'));
 renderStudyHistory(recent,sessList,bank,plan);
 recoveryPanel(left);
}

function renderMixed(parent,tree,questions,start){
 const rounds=tree.years.filter(y=>/^\d{4}$/.test(y.year)).reverse().flatMap(y=>
  y.rounds.map(r=>({key:y.year+'::'+r.roundKey,label:y.year+'년 '+r.roundKey})));
 if(!rounds.length)return;
 const box=section(parent,'회차 섞어 풀기','section','mixed-rounds');
 box.append(E('p','선택한 기간의 모든 과목에서 20문항씩 무작위로 뽑습니다.','muted'));
 const range=E('div','','mixed-range');
 function picker(title,index){
  const label=E('label'),select=E('select');
  rounds.forEach((r,i)=>{
   const opt=E('option',r.label);
   opt.value=String(i);
   opt.selected=i===index;
   select.append(opt);
  });
  label.append(E('span',title),select);
  range.append(label);
  return select;
 }
 const from=picker('시작 회차',0);
 range.append(E('span','~'));
 const to=picker('종료 회차',rounds.length-1);
 const summary=E('strong'),counts=E('div','','mixed-counts'),notice=E('small','','muted');
 const actions=E('div','','cta-row');
 box.append(range,summary,counts,notice,actions);
 let pools;
 function update(){
  const keys=new Set(rounds.slice(Number(from.value),Number(to.value)+1).map(r=>r.key));
  pools=new Map(tree.subjects.map(s=>[s.subject,[]]));
  for(const q of questions){
   if(keys.has(normalizeYear(q.year)+'::'+normalizeRound(q.round).key))pools.get(subjectFor(q)).push(q);
  }
  counts.replaceChildren();
  let total=0;
  for(const [name,pool] of pools){
   const n=Math.min(20,pool.length);
   total+=n;
   counts.append(E('span',name+' '+n+'문항','chip'));
  }
  summary.textContent=keys.size?keys.size+'개 회차 · 총 '+total+'문항':'시작 회차를 종료 회차보다 앞서거나 같게 선택해 주세요.';
  notice.textContent=total<20*pools.size&&keys.size?'20문항 미만인 과목은 보유 문항만 출제합니다.':'';
  counts.hidden=!keys.size;
  study.disabled=exam.disabled=!total;
 }
 function draw(mode){
  const picked=[];
  for(const pool of pools.values()){
   const remaining=pool.slice();
   for(let i=0;i<20&&remaining.length;i++){
    picked.push(remaining.splice(Math.floor(Math.random()*remaining.length),1)[0]);
   }
  }
  return start(mode,picked,true);
 }
 const study=button('랜덤 학습 시작',()=>draw('study'),'primary');
 const exam=button('랜덤 모의시험',()=>draw('exam'));
 actions.append(study,exam);
 from.onchange=to.onchange=update;
 update();
}


function renderStudyHistory(parent,list,bank,plan){
 const sessions=all('s:').filter(s=>records.has(s.bank)).sort((a,b)=>b.updated-a.updated);
 const groups=new Map(),separate=[],archive=[],hidden=[];
 const index=bank&&questionIndex(bank).byId;
 const key=bank&&bankKey(bank);
 for(const s of sessions){
  if(!hasStudyActivity(s)){hidden.push(s);continue}
  if(s.bank!==key){archive.push(s);continue}
  if(s.mode==='exam'||s.mixed){separate.push(s);continue}
  for(const pos of studyPositions(s,index).values()){
   const prev=groups.get(pos.name);
   if(!prev||(prev.s.done&&!s.done)||(prev.s.done===s.done&&prev.time<pos.time))groups.set(pos.name,pos);
  }
 }
 function entry(s,i=s.index,subject='',time=s.updated){
  const source=records.get(s.bank),q=questionIndex(source).byId.get(s.ids[i]);
  const mode=s.mode==='exam'?(s.mixed?'섞어풀기 모의시험':s.scopeKind==='official-sitting'?'정규 모의시험':'모의시험'):s.mixed?'회차 섞어풀기':'학습';
  const action=s.done?'결과':'이어하기';
  const btn=button((subject||mode)+' · '+action,()=>resumeSession(s,i),'ghost');
  const stat=subject&&plan.subjects.get(subject);
  const graded=Object.values(s.results).filter(v=>v==='정답'||v==='오답').length;
  const progress=stat?'누적 '+stat.solved+' / '+stat.total+' 풀이':graded+' / '+s.ids.length+' 채점';
  const year=normalizeYear(q?.year),round=normalizeRound(q?.round).key;
  const origin=/^\d{4}$/.test(year)&&round?year+'년 '+round+' · ':'';
  const position=(s.reading?'해설 읽기 · ':'')+origin+'문항 '+(i+1)+' / '+s.ids.length;
  btn.append(E('small',subject?progress:source.title+' · '+progress),E('small',position),E('small',date(time)));
  return btn;
 }
 const shown=new Set([...groups.values()].map(pos=>pos.s));
 for(const s of sessions){
  if(s.bank===key&&s.mode==='study'&&!s.mixed&&hasStudyActivity(s)&&!shown.has(s))archive.push(s);
 }
 archive.sort((a,b)=>b.updated-a.updated);
 const sorted=[...groups.values()].sort((a,b)=>b.time-a.time);
 for(const {s,i,name,time} of sorted)list.append(entry(s,i,name,time));
 if(!sorted.length&&!separate.length)list.append(E('p','아직 표시할 학습 기록이 없습니다.','muted'));
 function fold(label,items,open=false){
  if(!items.length)return;
  const details=E('details','','history-fold'),rows=E('div','','session-list');
  details.open=open;
  details.append(E('summary',label+' · '+items.length+'건'),rows);
  for(const s of items)rows.append(entry(s));
  parent.append(details);
 }
 fold('모의시험 · 회차 섞어풀기',separate,true);
 fold('과거 학습 기록 · 다른 문제은행 포함',archive);
 fold('풀이 내역 없는 기록',hidden);
}
