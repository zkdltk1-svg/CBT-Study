'use strict';

function download(name,blob) {
 const link=E('a'), url=URL.createObjectURL(blob);
 link.href=url;
 link.download=name;
 link.click();
 setTimeout(()=>URL.revokeObjectURL(url),30000);
}

const textDigest = value=>digest(new TextEncoder().encode(value));
const bankDigest = bank=>textDigest(JSON.stringify(manifestOf(bank)));

async function loadZip(file) {
 const bank=await readBank(file);
 if (await merge([[bankKey(bank),bank]])) {
  selectImported(bank);
  home();
 }
}

function selectImported(bank) {
 const currentBanks = banks();
 selected = (currentBanks.find(b=>b.id===bank.id) || currentBanks.find(b=>coversBank(b,bank)))?.id || '';
 scopeSel.initialized=false;
}

async function loadZips(files) {
 const rows=[], failures=[];
 for (const [index,file] of Array.from(files).entries()) {
  try {
   msg('문제은행 확인 중 · '+(index+1)+' / '+files.length);
   const bank = await readBank(file);
   rows.push([bankKey(bank),bank]);
  } catch(error) {
   failures.push((file.name||'ZIP')+' · '+error.message);
  }
 }
 if (rows.length && await merge(rows)) {
  selectImported(rows.at(-1)[1]);
  home();
 }
 if (failures.length) msg('처리 실패 · '+failures.join(' / '),true);
}

function noteParts(key) {
 const parts=JSON.parse(key.slice(2));
 insist(Array.isArray(parts) && parts.length===2 && parts.every(x=>typeof x==='string' && x.length) &&
        noteKey(...parts)===key,'백업 메모 키 오류');
 return parts;
}

function checkSession(key,session,snapshot) {
 const bank=snapshot.get(session.bank);
 insist(bank && bankKey(bank)===session.bank && session.bankId===bank.id && key===sessionKey(session),
  '기록에 대응하는 문제은행 버전을 먼저 가져오세요.');
 const byId=questionIndex(bank).byId;
 const ids=new Set(session.ids);
 insist(typeof session.id==='string' && session.id && ['study','exam'].includes(session.mode) &&
  Array.isArray(session.ids) && ids.size && ids.size===session.ids.length &&
  session.ids.every(id=>byId.has(id)) && Number.isSafeInteger(session.index) &&
  session.index>=0 && session.index<ids.size && Number.isFinite(session.updated) &&
  ['answers','results','marked'].every(f=>plain(session[f])) &&
  ['answers','results','marked','snapshot','resultTimes','confidence','elapsed'].every(f=>
   session[f]===undefined || (plain(session[f]) && Object.keys(session[f]).every(id=>ids.has(id)))),
  '학습 기록의 문항이나 위치가 올바르지 않습니다.');
 for (const [id,info] of Object.entries(session.snapshot||{})) {
  const q=byId.get(id);
  insist(plain(info) && info.rev===q.rev && info.answer?.kind===q.answer.kind &&
   same(info.answer.ids,q.answer.ids),'백업의 정답과 해당 문제은행 버전이 다릅니다.');
 }
 insist(Object.values(session.results).every(v=>['정답','오답','채점 제외','미응답'].includes(v)) &&
  Object.values(session.marked).every(v=>typeof v==='boolean'),'학습 기록의 채점 정보 오류');
}

async function merge(rows,{restoring=false}={}) {
 if (db) records=await freshRecords();
 await prepareBanks(rows);
 const add=[], conflicts=[], pending=new Map();
 let duplicates=0, skipped=0;
 const pinned=new Set(all('s:').map(s=>s.bank));
 const existing=banks();
 for (const [key,value] of rows) {
  const local=records.has(key)?records:pending;
  if (!local.has(key)) {
   if (key.startsWith('b:') && !restoring && !pinned.has(key) &&
       ![...records.keys()].some(k=>k.startsWith('n:') && k.startsWith('n:['+JSON.stringify(value.id)+',')) &&
       existing.some(b=>coversBank(b,value))) {
    skipped++;
    duplicates++;
    continue;
   }
   pending.set(key,value);
   add.push([key,value]);
   if (key.startsWith('b:')) existing.push(value);
  } else if (key.startsWith('b:') ? same(manifestOf(local.get(key)),manifestOf(value)) : same(local.get(key),value)) {
   duplicates++;
  } else conflicts.push([key,value]);
 }
 if (conflicts.some(([key])=>key.startsWith('b:')))
  throw Error('같은 버전의 문제은행 내용이 다릅니다. 변환기에서 버전을 올려 주세요.');
 const describe=([key,v])=>key.startsWith('b:')?v.title+' v'+v.version:
  key.startsWith('s:')?(v.mode==='exam'?'모의시험 ':'학습 ')+date(v.updated):'문항 메모 '+key.slice(2);
 const summary='추가 '+add.length+' · 중복 '+duplicates+(skipped?'(중복 회차 '+skipped+')':'')+' · 충돌 '+conflicts.length;
 const details=[['추가',add],['충돌',conflicts]].flatMap(([label,list])=>
  list.slice(0,5).map(row=>label+' · '+describe(row))).join('\n');
 if (!confirm(summary+'\n'+details+'\n추가 항목을 저장할까요? 충돌 항목은 개별 확인합니다.')) return false;
 for (const row of conflicts) {
  if (confirm(describe(row)+' 충돌 · 기존 항목을 가져온 값으로 교체할까요?')) add.push(row);
 }
 // Resolve references AFTER filtering and conflict decisions. The write transaction
 // also checks every required bank to cover a deletion while the dialog was open.
 const finalRows=new Map([...records,...add]);
 for (const [k,s] of add) if (k.startsWith('s:')) checkSession(k,s,finalRows);
 for (const [k,s] of records) if (k.startsWith('s:') && !records.has(s.bank) && finalRows.has(s.bank))
  checkSession(k,s,finalRows);
 await commit(add);
 msg(summary+' · 처리 완료');
 return true;
}

async function recordEvidence(snapshot) {
 const required=new Map(), notes=[];
 for (const [key,value] of snapshot) {
  if (key.startsWith('s:')) {
   if (!required.has(value.bank)) required.set(value.bank,new Set());
   for (const id of value.ids) required.get(value.bank).add(id);
  } else if (key.startsWith('n:')) notes.push(noteParts(key));
 }
 const {latest}=catalogue(snapshot);
 for (const [bid,qid] of notes) {
  if (!latest.has(bid)) continue;
  const key=bankKey(latest.get(bid));
  if (!required.has(key)) required.set(key,new Set());
  required.get(key).add(qid);
 }
 const links=[];
 for (const [key,ids] of required) {
  const bank=snapshot.get(key);
  if (!bank) continue;
  const evidence=questionIndex(bank).evidence;
  links.push([key,{hash:await bankDigest(bank),questions:[...ids].map(id=>[id,evidence.get(id)||null])}]);
 }
 return links;
}

async function backup(full) {
 const snapshot=await freshRecords();
 const rows=[...snapshot].filter(([k])=>k.startsWith('s:') || k.startsWith('n:') || (full && k.startsWith('b:')));
 const payload=JSON.stringify(rows);
 const pack={format:1,payload,sha256:await textDigest(payload)};
 if (!full) {
  pack.links=await recordEvidence(snapshot);
  pack.linkHash=await textDigest(pack.sha256+JSON.stringify(pack.links));
 }
 download('CBT-'+(full?'전체':'기록')+'-'+Date.now()+'.backup.json',
  new Blob([JSON.stringify(pack)],{type:'application/json'}));
 await commit([['last',Date.now()]]);
 if (db) records=await freshRecords();
 home();
 const count=rows.filter(([k])=>k.startsWith('s:')).length;
 msg('학습 기록 '+count+'건 포함 · 내려받은 파일을 확인하세요.');
}

// For a records-only restore, use one unambiguous target that can prove every
// question. A full backup always retains the exact original sessions and banks.
async function reconnect(rows,links,snapshot) {
 const sources=new Map(links), replacements=new Map(), notes=new Map();
 let rebound=0;
 for (const [key,link] of sources) {
  insist(typeof key==='string' && key.startsWith('b:') && plain(link) && Array.isArray(link.questions),
   '기록 연결 정보 오류');
  const exact=snapshot.get(key);
  if (exact) {
   insist(await bankDigest(exact)===link.hash,'기록과 현재 문제은행의 내용이 일치하지 않습니다.');
   continue;
  }
  const [originalId]=JSON.parse(key.slice(2));
  const candidates=catalogue(snapshot).visible.filter(bank=>link.questions.length &&
   link.questions.every(([,proof])=>proof && questionIndex(bank).byEvidence.get(proof)));
  if (candidates.length!==1) continue;
  const bank=candidates[0];
  const ids=new Map(link.questions.map(([id,proof])=>[id,questionIndex(bank).byEvidence.get(proof)]));
  replacements.set(key,{bank,ids});
  for (const [old,id] of ids) notes.set(noteKey(originalId,old),noteKey(bank.id,id));
 }
 const mapped=[];
 for (let [key,value] of rows) {
  if (key.startsWith('s:') && replacements.has(value.bank)) {
   const {bank,ids}=replacements.get(value.bank);
   insist(value.ids.every(id=>ids.has(id)),'복구할 문항의 근거가 없습니다.');
   value={...value,restoredFrom:{bank:value.bank,ids:value.ids},bank:bankKey(bank),bankId:bank.id,
    ids:value.ids.map(id=>ids.get(id))};
   for (const field of ['answers','results','marked','snapshot','resultTimes','confidence','elapsed']) {
    if (value[field]) value[field]=Object.fromEntries(Object.entries(value[field]).map(([id,v])=>[ids.get(id),v]));
   }
   rebound++;
  }
  mapped.push([notes.get(key)||key,value]);
 }
 if (rebound && !confirm('기존 문제은행과 일치하는 문항을 확인했습니다. 기록 '+rebound+
    '건을 현재 문제은행에 연결할까요?\n원본 백업 파일과 당시 채점 결과는 유지됩니다.')) return null;
 return mapped;
}

async function validateBackupRows(rows,snapshot) {
 insist(Array.isArray(rows),'백업 목록 오류');
 const merged=new Map(snapshot), keys=new Set();
 for (const row of rows) {
  insist(Array.isArray(row) && row.length===2,'백업 항목 오류');
  const [k,v]=row;
  insist(typeof k==='string' && plain(v) && !keys.has(k) && /^[bsn]:/.test(k),'백업 키 오류');
  keys.add(k);
  if (k.startsWith('b:')) {
   checkBank(v);
   insist(k===bankKey(v) && plain(v.images),'문제은행 ID 불일치');
   for (const [name,h] of Object.entries(v.hashes)) {
    const url=v.images[name];
    insist(typeof url==='string' && url.startsWith('data:image/png;base64,') &&
     await digest(await (await fetch(url)).arrayBuffer())===h,'백업 이미지 손상');
   }
  } else if (k.startsWith('n:')) {
   noteParts(k);
   insist(['mark','flag'].every(field=>v[field]===undefined || typeof v[field]==='boolean'),'메모 형식 오류');
  }
  merged.set(k,v);
 }
 for (const [k,s] of rows) if (k.startsWith('s:')) checkSession(k,s,merged);
}

async function restore(file) {
 const pack=JSON.parse(await file.text());
 insist(pack.format===1 && typeof pack.payload==='string' && await textDigest(pack.payload)===pack.sha256,
  '손상되거나 호환되지 않는 백업');
 let rows=JSON.parse(pack.payload);
 const snapshot=await freshRecords();
 if (pack.links!==undefined) {
  insist(Array.isArray(pack.links) && pack.linkHash===await textDigest(pack.sha256+JSON.stringify(pack.links)),
   '기록 연결 정보가 손상되었습니다.');
  rows=await reconnect(rows,pack.links,snapshot);
  if (!rows) return;
 }
 await validateBackupRows(rows,snapshot);
 if (await merge(rows,{restoring:true})) {
  scopeSel.initialized=false;
  home();
 }
}
