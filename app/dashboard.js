'use strict';

function recommendationHeader(bank,plan,launch) {
 const wrap=E('section','','today-card');
 wrap.dataset.panel='today';
 const main=E('div','','today-plan');
 const caption=E('div','','today-caption');
 const {today,due,unseen,week,attempts,previous,yes}=plan;
 const count=due.length||unseen.length;
 caption.append(E('span',dayLabel(today)+' · 오늘의 학습'),E('span',bank.title,'today-bank'));
 main.append(caption);
 const pending=due.length>0;
 const title=pending?'복습할 문제 '+due.length+'개':unseen.length?'새 문제 '+count+'개로 시작해요':'오늘의 복습을 마쳤어요';
 main.append(E('h2',title));
 const reason=pending?['모르는 문제','반복 오답','최근 오답','확신이 낮은 정답','간격 복습']
  .map(key=>[key,due.filter(q=>plan.schedule.get(q.id).reason===key).length])
  .filter(([,n])=>n).map(([key,n])=>key+' '+n).join(' · '):
  unseen.length?'아직 풀지 않은 '+unseen.length+'문항 중 원문 순서로 골랐습니다.':
  plan.next?'다음 복습은 '+dayLabel(plan.next)+'입니다.':'아래에서 학습할 범위를 선택하세요.';
 main.append(E('p',reason,'today-caption'));
 const actions=E('div','','today-actions');
 if (count) {
  const picked=pending?due:unseen;
  const go=button((pending?'복습':'새 문제')+' '+count+'문항 풀기',()=>launch(picked),'primary');
  go.dataset.action='start-daily';
  actions.append(go);
 }
 const last=all('s:').filter(s=>s.bankId===bank.id && !s.done && hasStudyActivity(s) && records.has(s.bank)).sort((a,b)=>b.updated-a.updated)[0];
 if (last) {
  const resume=button('이어풀기 · '+(last.index+1)+'/'+last.ids.length,()=>resumeSession(last),'ghost');
  resume.dataset.action='resume-latest';
  actions.append(resume);
 }
 const custom=button('범위 선택',()=>document.querySelector('#scope-panel')?.scrollIntoView?.({block:'start'}),'ghost');
 custom.dataset.action='choose-scope';
 actions.append(custom);
 main.append(actions);
 const chart=E('div','','week');
 const top=E('div','','week-head');
 top.append(E('strong','최근 7일'),E('span',attempts+'회 풀이'+(attempts?' · 정답률 '+Math.round(100*yes/attempts)+'%':'')));
 const bars=E('div','','week-bars');
 const max=Math.max(1,...week.map(d=>d.total));
 const foot=E('div','','week-detail');
 const change=attempts-previous;
 const insight=previous?'직전 7일 대비 '+(change>0?'+':'')+change+'회':'채점한 날을 선택해 상세 기록을 확인하세요.';
 foot.textContent=insight;
 foot.setAttribute?.('aria-live','polite');
 for (const day of week) {
  const label=day.day===today?'오늘':'일월화수목금토'[new Date(day.day*86400000).getUTCDay()];
  const column=button('',()=>{
   for (const item of bars.children) item.setAttribute?.('aria-pressed',String(item===column));
   foot.textContent=dayLabel(day.day)+' · 정답 '+day.yes+' · 오답 '+(day.total-day.yes)+
    (day.elapsed?' · 활동 '+questionDuration(day.elapsed):'');
  },'day-bar');
  const track=E('span','','day-track');
  const fill=E('span','','day-fill');
  fill.style.height=day.total?Math.max(6,100*day.total/max)+'%':'0';
  track.append(fill);
  column.append(E('span',String(day.total),'day-value'),track,E('span',label,'day-name'));
  column.setAttribute?.('aria-label',dayLabel(day.day)+' 채점 '+day.total+'회');
  column.setAttribute?.('aria-pressed','false');
  bars.append(column);
 }
 chart.append(top,bars,foot);
 wrap.append(main,chart);
 return wrap;
}

function reviewTools(parent,plan,launch) {
 const box=section(parent,'복습 도구','section','review-tools');
 const actions=E('div','','review-actions');
 const pick=(name,questions)=>{
  if (!questions.length) return;
  const item=button(name+' · '+questions.length+'문항',()=>launch(questions),'ghost');
  actions.append(item);
 };
 pick('반복 오답',plan.wrong.filter(q=>plan.schedule.get(q.id).repeat));
 pick('모르는 문제',plan.flagged);
 pick('확신 낮음',plan.uncertain);
 if (plan.weak.length) {
  const first=plan.weak[0];
  box.append(E('p','최근 오답이 가장 많은 과목','muted'),E('strong',first.name),
   E('p',first.solved+'문항 중 오답 '+first.wrong+'개 · 정답률 '+Math.round(100*first.yes/first.solved)+'%','muted'));
  pick('이 과목 오답',plan.wrong.filter(q=>subjectFor(q)===first.name));
 } else box.append(E('p','채점한 문항에서 복습할 과목과 오답을 찾아 드립니다.','muted'));
 box.append(actions);
 const settings=E('details','','plan-settings');
 settings.append(E('summary','복습 간격 설정'));
 const option=(title,values,key,initial)=>{
  const label=E('label','', 'plan-setting');
  const input=E('select');
  for (const [value,text] of values) {
   const entry=E('option',text);
   entry.value=String(value);
   entry.selected=value===(uiSettings[key]??initial);
   input.append(entry);
  }
  input.dataset.plan=key;
  input.onchange=()=>run(()=>{saveSettings({[key]:input.value});home()});
  label.append(E('span',title),input);
  settings.append(label);
 };
 option('정답 복습 간격',[['normal','3 · 7 · 14 · 30일'],['short','1 · 3 · 7 · 14일']],'pace','normal');
 settings.append(E('p','모르는 문제는 오늘, 오답과 확신이 낮은 정답은 다음 날 추천합니다. 연속 정답 횟수에 따라 복습 간격을 늘립니다. 자기 채점도 같은 기준을 씁니다.','muted'));
 box.append(settings);
}

async function resumeSession(session,index=session.index) {
 const items=[['active',session.id]];
 if(index!==session.index)items.push([sessionKey(session),{...session,index}]);
 await commit(items);
 if(session.mode==='study'&&typeof session.reading==='boolean'&&session.reading!==uiSettings.together){
  setTogether(session.reading);
 }
 current=session.id;
 await clock();
 show();
}

function attemptLog(parent,bank,session,q) {
 const id=q.id;
 const card=E('div','','reflection');
 const status=session.results[id];
 const answer=session.snapshot?.[id]?.answer || q.answer;
 const answerText=q.type!=='choice'?'원문 대조 후 자기 채점':
  answer.kind==='none'?'채점 제외':answer.kind==='all'?'모두 정답':'정답 '+answer.ids.join(' · ')+'번';
 const headline=E('div','','grade-head');
 headline.append(E('strong',status==='채점 제외'&&q.type!=='choice'?'자기 채점 대기':status),
  E('span',answerText));
 if (session.elapsed?.[id]>=1000) headline.append(E('small','활동 '+questionDuration(session.elapsed[id])));
 card.append(headline);
 if (status==='정답' || status==='오답') {
  const line=E('div','','confidence');
  line.append(E('span','풀이 확신도'));
  for (const [v,label] of [['sure','확실해요'],['unsure','헷갈려요'],['guess','찍었어요']]) {
   const selected=session.confidence?.[id]===v;
   const control=button(label,()=>change(t=>{
    t.confidence??={};
    if (selected) delete t.confidence[id];
    else t.confidence[id]=v;
   }),selected?'selected':'ghost');
   control.setAttribute?.('aria-pressed',String(selected));
   control.dataset.confidence=v;
   line.append(control);
  }
  card.append(line);
 }
 const h=historyFor(bank,id).get(id);
 const note=linkedNote(bank.id,id);
 if (h?.attempts) {
  const plan=reviewSchedule(h,note,studyDay(),uiSettings.pace);
  card.append(E('p','누적 '+h.attempts+'회 · 오답 '+h.wrongCount+'회 · '+
   (plan.ready?'오늘 복습 대상':dayLabel(plan.due)+' 복습 예정'),'muted'));
 }
 const memo=E('textarea','','memo');
 memo.value=note.memo||'';
 memo.placeholder='이 문항에 메모 남기기';
 memo.maxLength=4000;
 memo.rows=2;
 memo.setAttribute?.('aria-label','개인 메모');
 const saved=E('small',memo.value?'저장된 메모':'기기에 자동 저장됩니다.','memo-state');
 saved.setAttribute?.('role','status');
 memo.oninput=()=>{
  const text=memo.value;
  saved.textContent='저장 중';
  run(async()=>{
   try {
    await commit(noteChanges(bank.id,id,{memo:text}));
    if (memo.value===text) saved.textContent='저장 완료';
   } catch(e) {
    saved.textContent='저장 실패 · 내용을 복사해 두세요.';
    throw e;
   }
  });
 };
 card.append(memo,saved);
 parent.append(card);
}
