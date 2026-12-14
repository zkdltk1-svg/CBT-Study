'use strict';

// Use local calendar dates so crossing midnight and daylight saving changes
// behave like the dates shown in the study calendar.
function studyDay(value=Date.now()) {
 const d=new Date(value);
 return Math.floor(Date.UTC(d.getFullYear(),d.getMonth(),d.getDate())/86400000);
}

function dayLabel(day) {
 const d=new Date(day*86400000);
 return (d.getUTCMonth()+1)+'월 '+d.getUTCDate()+'일';
}

function reviewSchedule(history,note,today=studyDay(),pace='normal') {
 const recent=history?.graded?.[0];
 const times=history?.graded||[];
 const wrong=history?.wrongCount||0;
 const blank=history?.latestSubmission==='미응답';
 const unsure=recent && ['unsure','guess'].includes(recent.confidence);
 let streak=0;
 for (const item of times) {
  if (item.result!=='정답' || ['unsure','guess'].includes(item.confidence)) break;
  streak++;
 }
 const intervals=pace==='short'?[1,3,7,14]:[3,7,14,30];
 const gap=!recent?null:note.flag?0:recent.result==='오답'||unsure?1:intervals[Math.min(streak,4)-1];
 const due=recent && Number.isFinite(recent.time) ? studyDay(recent.time)+gap : null;
 const ready=Boolean(note.flag || (due!==null && due<=today));
 const reason=note.flag?'모르는 문제':!recent?(blank?'미응답':'아직 안 푼 문제'):
  recent.result==='오답'?(wrong>1?'반복 오답':'최근 오답'):unsure?'확신이 낮은 정답':'간격 복습';
 const priority=note.flag?0:recent?.result==='오답'?1:unsure?2:3;
 return {due,ready,reason,priority,wrong,streak,blank,unsure:Boolean(unsure),
  unseen:!recent,repeat:wrong>=2,bookmark:Boolean(note.mark),memo:Boolean(note.memo?.trim())};
}

function learningSummary(bank,questions,history,today=studyDay(),pace='normal') {
 const week=Array.from({length:7},(_,i)=>({day:today+i-6,total:0,yes:0,elapsed:0}));
 const subjects=new Map(), schedule=new Map(), due=[], unseen=[], wrong=[], flagged=[], uncertain=[];
 let attempts=0,yes=0,previous=0,next=null;
 for (const q of questions) {
  const h=history.get(q.id),note=linkedNote(bank.id,q.id);
  const plan=reviewSchedule(h,note,today,pace);
  schedule.set(q.id,plan);
  if (plan.ready) due.push(q);
  else if (plan.due!==null && (next===null || plan.due<next)) next=plan.due;
  if (plan.unseen && !plan.ready) unseen.push(q);
  if (h?.latest==='오답') wrong.push(q);
  if (note.flag) flagged.push(q);
  if (plan.unsure) uncertain.push(q);
  const name=subjectFor(q);
  if (!subjects.has(name)) subjects.set(name,{name,total:0,solved:0,wrong:0,yes:0});
  const subject=subjects.get(name);
  subject.total++;
  if (!h?.attempts) continue;
  subject.solved++;
  if (h.latest==='오답') subject.wrong++;
  else subject.yes++;
  for (const item of h.graded) {
   const index=studyDay(item.time)-(today-6);
   if (index>=0 && index<7) {
    const day=week[index];
    day.total++;
    day.elapsed+=item.elapsed||0;
    attempts++;
    if (item.result==='정답') {day.yes++;yes++}
   } else if (index>=-7 && index<0) previous++;
  }
 }
 due.sort((a,b)=>{
  const x=schedule.get(a.id),y=schedule.get(b.id);
  return x.priority-y.priority || y.wrong-x.wrong || x.due-y.due;
 });
 const weak=[...subjects.values()].filter(v=>v.wrong).sort((a,b)=>b.wrong-a.wrong || a.yes/a.solved-b.yes/b.solved);
 return {due,unseen,wrong,flagged,uncertain,week,subjects,weak,schedule,next,today,attempts,yes,previous};
}

const questionDuration=ms=>ms>=60000?Math.floor(ms/60000)+'분 '+Math.floor(ms/1000)%60+'초':Math.round(ms/1000)+'초';

// Timing is informational. The exam deadline is always enforced independently.
let attention=null;
const IDLE_CEILING=90000;

function countAttention(now=Date.now()) {
 if (!attention) return;
 if (!document.hidden) attention.pending+=Math.max(0,Math.min(now-attention.since,IDLE_CEILING));
 attention.since=now;
}

function trackQuestion(session,id) {
 if (session.done || session.results[id]) {
  attention=null;
  return;
 }
 if (!attention || attention.session!==session.id || attention.id!==id) {
  attention={session:session.id,id,pending:0,since:Date.now()};
 }
}

function addElapsed(session) {
 if (!attention || attention.session!==session.id) return;
 countAttention();
 const {id,pending}=attention;
 session.elapsed??={};
 session.elapsed[id]=(session.elapsed[id]||0)+pending;
 attention.pending=0;
}

for (const event of ['pointerdown','keydown','wheel','touchstart']) {
 document.addEventListener(event,()=>countAttention(),{passive:true});
}
document.addEventListener('visibilitychange',()=>{
 if (!attention) return;
 const now=Date.now();
 if (document.hidden) {
  attention.pending+=Math.max(0,Math.min(now-attention.since,IDLE_CEILING));
 }
 attention.since=now;
});
