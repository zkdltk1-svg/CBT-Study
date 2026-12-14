'use strict';

// The active tab is a cache. Backups and destructive actions use IndexedDB snapshots.
const bankKey = bank => 'b:' + JSON.stringify([bank.id, bank.version]);
const sessionKey = session => 's:' + session.id;
const same = (a,b) => JSON.stringify(a) === JSON.stringify(b);
const all = prefix => [...records].filter(([k]) => k.startsWith(prefix)).map(([,v]) => v);
const banks = () => {
 const latest = new Map();
 for (const bank of all('b:')) {
  if (!latest.has(bank.id) || latest.get(bank.id).version < bank.version) latest.set(bank.id, bank);
 }
 return [...latest.values()];
};

function readSnapshot(store, done, filter=()=>true) {
 const result = new Map();
 const cursor = store.openCursor();
 cursor.onsuccess = () => {
  const row = cursor.result;
  if (!row) return done(result);
  if (filter(row.key)) result.set(row.key, row.value);
  row.continue();
 };
}

function freshRecords(filter) {
 if (!db) return Promise.resolve(new Map([...records].filter(([k]) => !filter || filter(k))));
 return new Promise((resolve,reject) => {
  const tx = db.transaction('items');
  let snapshot;
  readSnapshot(tx.objectStore('items'), map => { snapshot = map; }, filter);
  tx.oncomplete = () => resolve(snapshot);
  tx.onabort = () => reject(tx.error || Error('저장된 자료를 확인할 수 없습니다.'));
 });
}

async function openDB() {
 db = await new Promise((resolve,reject) => {
  const request = indexedDB.open('certificate-cbt', 1);
  request.onupgradeneeded = () => request.result.createObjectStore('items');
  request.onerror = () => reject(request.error);
  request.onsuccess = () => resolve(request.result);
 });
 db.onversionchange = () => {
  db.close();
  msg('저장소 버전이 변경되었습니다. 화면을 새로고침하세요.', true);
 };
 records = await freshRecords();
}

function commit(items) {
 return new Promise((resolve,reject) => {
  const tx = db.transaction('items', 'readwrite');
  const store = tx.objectStore('items');
  const incoming = new Map(items);
  const required = new Set();
  let conflict = false;
  const cancel = () => {
   if (!conflict) {
    conflict = true;
    tx.abort();
   }
  };
  tx.onabort = () => reject(conflict ?
   Error('다른 창에서 자료가 변경되었습니다. 새로고침 후 다시 시도하세요.') :
   tx.error || Error('저장 취소'));
  tx.oncomplete = () => {
   for (const [key,value] of items) records.set(key,value);
   resolve();
  };
  for (const [key,value] of items) {
   if (key.startsWith('s:')) required.add(value.bank);
   if (key === 'active' && value) required.add('s:' + value);
   const read = store.get(key);
   read.onsuccess = () => {
    if (conflict) return;
    if (!['active','last'].includes(key) && !same(read.result, records.get(key))) return cancel();
    try { store.put(value, key); } catch (e) { reject(e); tx.abort(); }
   };
  }
  // A stale tab cannot recreate a session after its bank has been deleted.
  for (const key of required) {
   if (incoming.has(key)) continue;
   const exists = store.count(key);
   exists.onsuccess = () => { if (!exists.result) cancel(); };
  }
 });
}

function deletionRows(snapshot, bankId) {
 return new Map([...snapshot].filter(([key,value]) =>
  (key.startsWith('b:') && value?.id === bankId) ||
  (key.startsWith('s:') && value?.bankId === bankId)));
}

function removeKeys(keys) {
 // Production deletes are always checked and applied in a single transaction.
 if (db) throw Error('삭제할 문제은행을 다시 확인하세요.');
 for (const key of keys) records.delete(key);
}

async function deleteBankTransactional(bankId, expected) {
 const removed = new Set([...expected].filter(([k])=>k.startsWith('s:')).map(([,s])=>s.id));
 if (!db) {
  const keys = [...expected.keys()];
  if (removed.has(records.get('active'))) keys.push('active');
  await removeKeys(keys);
  return;
 }
 await new Promise((resolve,reject) => {
  const tx = db.transaction('items','readwrite');
  const store = tx.objectStore('items');
  let conflict = false;
  let snapshot;
  tx.onabort = () => reject(conflict ?
   Error('삭제 확인 중 다른 창에서 기록이 바뀌었습니다. 아무것도 삭제하지 않았습니다. 새로고침 후 다시 확인하세요.') :
   tx.error || Error('삭제 취소'));
  tx.oncomplete = () => { records = snapshot; resolve(); };
  readSnapshot(store, currentRows => {
   snapshot = currentRows;
   const actual = deletionRows(snapshot, bankId);
   if (actual.size !== expected.size || [...actual].some(([k,v])=>!same(v,expected.get(k)))) {
    conflict = true;
    tx.abort();
    return;
   }
   if (removed.has(snapshot.get('active'))) actual.set('active',null);
   for (const key of actual.keys()) {
    store.delete(key);
    snapshot.delete(key);
   }
  });
 });
 if (removed.has(current)) current = null;
}

async function deleteBank(bank) {
 const expected = deletionRows(await freshRecords(), bank.id);
 if (!expected.has(bankKey(bank))) throw Error('문제은행이 변경됐습니다. 새로고침 후 확인하세요.');
 const count = [...expected.keys()].filter(k=>k.startsWith('s:')).length;
 const prompt = bank.title + ' 문제은행' + (count ? '과 관련 학습 기록 '+count+'건' : '') +
  '을 삭제할까요?\n이 작업은 되돌릴 수 없습니다. 북마크와 개인 메모는 보존됩니다.';
 if (!confirm(prompt)) return;
 await deleteBankTransactional(bank.id, expected);
 selected = banks()[0]?.id || '';
 scopeSel.initialized = false;
 home();
 msg(bank.title+' · 삭제 완료');
}

async function backup(full) {
 const snapshot = await freshRecords(k=>k.startsWith('s:') || k.startsWith('n:') || (full && k.startsWith('b:')));
 const payload = JSON.stringify([...snapshot]);
 const sha256 = await digest(new TextEncoder().encode(payload));
 download('CBT-'+(full?'전체':'기록')+'-'+Date.now()+'.backup.json',
  new Blob([JSON.stringify({format:1,payload,sha256})],{type:'application/json'}));
 await commit([['last',Date.now()]]);
 if (db) records = await freshRecords();
 home();
 const count = [...snapshot.keys()].filter(k=>k.startsWith('s:')).length;
 msg('학습 기록 '+count+'건 포함 · 내려받은 파일을 확인하세요.');
}
