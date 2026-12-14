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
 insist((session.snapshot===undefined || plain(session.snapshot)) && typeof session.id==='string' && session.id && ['study','exam'].includes(session.mode) &&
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
  Object.values(session.marked).every(v=>typeof v==='boolean') &&
  Object.values(session.confidence||{}).every(v=>['sure','unsure','guess'].includes(v)) &&
  Object.values(session.elapsed||{}).every(v=>Number.isFinite(v) && v>=0),'학습 기록의 채점 정보 오류');
}

async function merge(rows,{restoring=false}={}) {
 if (db) records=await freshRecords();
 await prepareBanks(rows);
 const add=[], repairs=[], conflicts=[], pending=new Map();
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
   if (db && key.startsWith('b:') && records.has(key) && pendingMedia.has(value) && usesMedia(local.get(key))) {
    repairs.push([key,value]);
   }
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
 if (repairs.length && confirm('동일한 대형 문제은행 '+repairs.length+
     '개의 이미지도 원본에서 다시 저장할까요?\n표시되지 않거나 손상된 이미지를 복구할 때 선택하세요. 기록은 유지됩니다.')) {
  add.push(...repairs);
 }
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
 const {snapshot,assets}=await backupSnapshot(full);
 const rows=[...snapshot].filter(([k])=>k.startsWith('s:') || k.startsWith('n:') || (full && k.startsWith('b:')));
 const name='CBT-'+(full?'전체':'기록')+'-'+Date.now();
 const banks=rows.filter(([k])=>k.startsWith('b:')).map(([,b])=>b);
 const large=full && (banks.some(usesMedia) || banks.reduce((n,b)=>n+
  Object.values(b.images).reduce((t,url)=>t+url.length,0),0)>16*1024**2);
 if (large) {
  msg('이미지와 기록을 검증하고 있습니다.');
  download(name+'.cbtbackup',await binaryBackup(rows,assets));
 } else {
  const payload=JSON.stringify(rows);
  const pack={format:1,payload,sha256:await textDigest(payload)};
  if (!full) {
   pack.links=await recordEvidence(snapshot);
   pack.linkHash=await textDigest(pack.sha256+JSON.stringify(pack.links));
  }
  download(name+'.backup.json',new Blob([JSON.stringify(pack)],{type:'application/json'}));
 }
 await commit([['last',Date.now()]]);
 if (db) records=await freshRecords();
 home();
 const count=rows.filter(([k])=>k.startsWith('s:')).length;
 msg('학습 기록 '+count+'건 포함 · 내려받은 파일을 확인하세요.');
}

// For a records-only restore, use one unambiguous target that can prove every
// question. A full backup always retains the exact original sessions and banks.
async function reconnect(rows,links,snapshot,inspectOnly=false) {
 const sources=new Map(links), replacements=new Map(), notes=new Map();
 insist(sources.size===links.length,'중복된 기록 연결 정보입니다.');
 const originals=new Set();
 for(const [key] of rows){
  insist(!originals.has(key),'백업 키 오류');
  originals.add(key);
 }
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
 const mapped=new Map();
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
  const dest=notes.get(key)||key;
  if (mapped.has(dest)) {
   insist(key.startsWith('n:') && same(mapped.get(dest),value),'겹치는 문항의 메모가 서로 다릅니다. 전체 백업을 사용하세요.');
  }
  mapped.set(dest,value);
 }
 if (rebound && !inspectOnly && !confirm('기존 문제은행과 일치하는 문항을 확인했습니다. 기록 '+rebound+
    '건을 현재 문제은행에 연결할까요?\n원본 백업 파일과 당시 채점 결과는 유지됩니다.')) return null;
 return [...mapped];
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
   insist(k===bankKey(v),'문제은행 ID 불일치');
   if (pendingMedia.has(v)) {
    insist(Object.values(v.hashes).every(hash=>pendingMedia.get(v).has(hash)),'누락된 이미지입니다.');
   } else {
    insist(plain(v.images) && Object.keys(v.images).length===Object.keys(v.hashes).length,'백업 이미지 목록 오류');
    await batched(Object.keys(v.hashes),name=>inlineBlob(v,name));
   }
  } else if (k.startsWith('n:')) {
   noteParts(k);
   insist(['mark','flag'].every(field=>v[field]===undefined || typeof v[field]==='boolean'),'메모 형식 오류');
   insist(v.memo===undefined || typeof v.memo==='string','메모 내용 오류');
  }
  merged.set(k,v);
 }
 for (const [k,s] of rows) if (k.startsWith('s:')) checkSession(k,s,merged);
}

async function decodeBackup(file) {
 if (await file.slice(0,BACKUP_MAGIC.length).text()===BACKUP_MAGIC)
  return {rows:await readBinaryBackup(file),format:2};
 const pack=JSON.parse(await file.text());
 insist(pack.format===1 && typeof pack.payload==='string' && await textDigest(pack.payload)===pack.sha256,
  '손상되거나 호환되지 않는 백업');
 const rows=JSON.parse(pack.payload);
 if (pack.links!==undefined) {
  insist(Array.isArray(pack.links) && pack.linkHash===await textDigest(pack.sha256+JSON.stringify(pack.links)),
   '기록 연결 정보가 손상되었습니다.');
 }
 return {rows,format:1,links:pack.links};
}

async function restore(file,inspectOnly=false) {
 msg('백업 파일의 문항과 이미지를 확인하고 있습니다.');
 let {rows,links}=await decodeBackup(file);
 const snapshot=await freshRecords();
 if (links) {
  rows=await reconnect(rows,links,snapshot,inspectOnly);
  if (!rows) return;
 }
 await validateBackupRows(rows,snapshot);
 if (inspectOnly) {
  const count=prefix=>rows.filter(([key])=>key.startsWith(prefix)).length;
  const notice='백업 검사 통과 · 문제은행 '+count('b:')+'개 · 학습 기록 '+count('s:')+'건 · 문항 메모 '+count('n:')+'건';
  const result=document.querySelector('#backup-result');
  if (result) result.textContent=notice+' · 저장된 내용은 변경되지 않았습니다.';
  msg(notice);
  return;
 }
 if (await merge(rows,{restoring:true})) {
  scopeSel.initialized=false;
  home();
 }
}

async function inspectLibrary() {
 msg('저장된 기록과 이미지의 무결성을 확인하고 있습니다.');
 const {snapshot,assets}=await backupSnapshot(true);
 const verified=new Set();
 let banks=0, sessions=0;
 for (const [key,value] of snapshot) {
  if (key.startsWith('s:')) {
   checkSession(key,value,snapshot);
   sessions++;
  } else if (key.startsWith('b:')) {
   checkBank(value);
   banks++;
   await batched(Object.entries(value.hashes),async ([name,hash])=>{
    if (!usesMedia(value)) await inlineBlob(value,name);
    else if (!verified.has(hash)) await verifyImage(assets.get(hash),hash);
    verified.add(hash);
   });
  }
 }
 const label='저장 자료 검사 통과 · 문제은행 '+banks+'개 · 기록 '+sessions+'건 · 이미지 '+verified.size+'종';
 const result=document.querySelector('#backup-result');
 if (result) result.textContent=label;
 msg(label);
}

function recoveryPanel(parent) {
 const panel=section(parent,'백업 및 복원');
 const row=E('div','','bank-actions');
 const inspect=E('div','','bank-actions');
 const help=E('details','','recovery-help');
 help.append(E('summary','어떤 백업을 보관해야 하나요?'),
  E('p','전체 백업에 문제은행, 원문 이미지, 학습 기록과 메모가 모두 들어갑니다. 기록 전용 파일은 복원할 기기에 해당 문제은행이 있어야 합니다.'),
  E('p','기기를 바꾸거나 브라우저 데이터를 지우기 전에 전체 백업 파일을 다른 저장장치에 보관하고 파일 검사를 실행하세요.'));
 row.append(button('학습 기록 백업',()=>backup(false),'ghost'),button('전체 백업',()=>backup(true),'ghost'),
  button('백업 복원',()=>pick('.json,.cbtbackup',file=>restore(file)),'ghost'));
 inspect.append(button('백업 파일 검사',()=>pick('.json,.cbtbackup',file=>restore(file,true)),'ghost'));
 if (db) inspect.append(button('저장 자료 검사',inspectLibrary,'ghost'));
 if (db && all('b:').some(b=>b.images && Object.values(b.images).reduce((n,s)=>n+s.length,0)>INLINE_LIMIT))
  inspect.append(button('저장 공간 최적화',optimizeStorage,'ghost'));
 const checked=E('p','','muted');
 checked.id='backup-result';
 checked.setAttribute?.('role','status');
 panel.append(row,E('p','최근 백업 파일 생성 · '+(records.get('last')?date(records.get('last')):'기록 없음'),'muted'),
  inspect,checked,help);
}
