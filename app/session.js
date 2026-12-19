'use strict';

const active=()=>records.get('s:'+current);

function editSession(current) {
 const next={...current};
 for (const key of ['answers','marked','results','resultTimes','confidence','elapsed']) {
  if (current[key]) next[key]={...current[key]};
 }
 return next;
}

function hasStudyActivity(s){
 return s.mode==='exam'||s.done||s.reading||s.wasReading||
  Object.keys(s.results).length>0||Object.values(s.answers).some(v=>v!=null&&v!=='')||
  Object.values(s.marked||{}).some(Boolean);
}

function studyPositions(s,index){
 const positions=new Map();
 function add(i,time){
  const q=index.get(s.ids[i]);
  if(!q||!Number.isInteger(i)||!Number.isFinite(time))return;
  const name=subjectFor(q);
  if(!positions.has(name)||positions.get(name).time<=time)positions.set(name,{s,i,time,name});
 }
 if(Array.isArray(s.studyPositions)){
  for(const pair of s.studyPositions)if(Array.isArray(pair))add(pair[0],pair[1]);
 }else{
  // Legacy sessions only stored one cursor plus individual answer times.
  s.ids.forEach((id,i)=>{
   if(s.results[id]||s.answers[id]!=null)add(i,s.resultTimes?.[id]||s.updated);
  });
 }
 add(s.index,s.updated);
 return positions;
}

function rememberStudyPosition(s){
 if(s.mode!=='study')return;
 s.reading=Boolean(uiSettings.together);
 if(s.reading)s.wasReading=true;
 if(s.mixed)return;
 const byId=questionIndex(records.get(s.bank)).byId;
 s.studyPositions=Array.from(studyPositions(s,byId).values(),({i,time})=>[i,time]);
}

async function change(mut,unknownId=null) {
 const old=active();
 if (!old) return;
 const session=editSession(old);
 addElapsed(session);
 mut(session);
 session.updated=Date.now();
 rememberStudyPosition(session);
 session.resultTimes??={};
 const changes=new Map();
 if (unknownId) {
  for (const [k,v] of noteChanges(session.bankId,unknownId,{flag:true})) changes.set(k,v);
 }
 for (const [id,result] of Object.entries(session.results)) {
  if (result===old.results[id]) continue;
  session.resultTimes[id]=session.updated;
  if (result==='정답' && linkedNote(session.bankId,id).flag) {
   for (const [k,v] of noteChanges(session.bankId,id,{flag:false})) changes.set(k,v);
  }
 }
 changes.set(sessionKey(session),session);
 await commit([...changes]);
 show();
 await Promise.all(screenImages);
}

function grade(q,answer) {
 if (!auditAllowsStudy(q)) return '채점 제외';
 if (answer===undefined || answer==='') return '미응답';
 if (answer==='__unknown__') return '오답';
 if (q.type!=='choice' || q.answer.kind==='none') return '채점 제외';
 return q.answer.kind==='all' || q.answer.ids.includes(answer) ? '정답' : '오답';
}

async function finish(auto=false) {
 const session=active();
 if (!session || session.done) return;
 const bank=records.get(session.bank);
 if (!bank) {
  current=null;
  await commit([['active',null]]);
  home();
  msg('연결된 문제은행이 없어 학습 서재로 이동했습니다.');
  return;
 }
 const blank=session.ids.filter(id=>session.answers[id]===undefined || session.answers[id]==='').length;
 if (!auto && !confirm('미응답 '+blank+'문항 · 제출할까요?')) return;
 saveSettings({omrOpen:false});
 const questions=questionIndex(bank).byId;
 await change(t=>{
  t.done=true;
  for (const id of t.ids) {
   const q=questions.get(id);
   t.results[id]??=grade({...q,answer:t.snapshot?.[id]?.answer||q.answer},t.answers[id]);
  }
 });
 msg(auto?'제한시간 종료 · 자동 제출':'제출 완료');
}

async function clock() {
 const session=active();
 if (!session || session.done || !session.deadline) return;
 const sec=Math.ceil((session.deadline-Date.now())/1000);
 if (sec<=0) return finish(true);
 const timer=document.querySelector('#timer');
 if (timer) timer.textContent='남은 시간 '+Math.floor(sec/60)+'분 '+sec%60+'초';
}

function renderScore(parent,session,bank) {
 const stat=section(parent,'결과 요약');
 const questions=questionIndex(bank).byId;
 const groups=new Map();
 let totalYes=0;
 for (const id of session.ids) {
  const sub=subjectFor(questions.get(id));
  if (!groups.has(sub)) groups.set(sub,{yes:0,total:0,blank:0});
  const group=groups.get(sub);
  const result=session.results[id];
  if (result!=='채점 제외') group.total++;
  if (result==='미응답') group.blank++;
  if (result==='정답') { group.yes++; totalYes++; }
 }
 const rule=session.rule;
 if (rule) {
  const passed=totalYes*100/session.ids.length>=rule.passPercent &&
   [...groups.values()].every(g=>g.total && 100*g.yes/g.total>=rule.subjectFloorPercent);
  stat.append(E('p',rule.name+' · '+totalYes*rule.points+'점 · 개인 설정 기준 '+(passed?'통과':'미달')));
 }
 for (const [sub,{yes,total,blank}] of groups) {
  const rate=total ? 100*yes/total : 0;
  progressRow(stat,sub,'정답 '+yes+'/'+total+' ('+(total?Math.round(rate)+'%':'—')+') · 미응답 '+blank,rate);
 }
}
