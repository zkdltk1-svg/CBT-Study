'use strict';

// The active tab is a cache. Backups and destructive actions use IndexedDB snapshots.
const bankKey = bank => 'b:' + JSON.stringify([bank.id, bank.version]);
const sessionKey = session => 's:' + session.id;
const same = (a,b) => JSON.stringify(a) === JSON.stringify(b);
const all = prefix => [...records].filter(([k]) => k.startsWith(prefix)).map(([,v]) => v);
const banks = () => catalogue(records).visible;

async function prepareBanks(snapshot) {
 for (const [key,value] of snapshot) if (key.startsWith('b:')) await verifyEdition(value);
 return snapshot;
}

// A large answer snapshot is immutable. Give it a side row in the SAME
// transaction. The API and exported records always contain the complete object.
const frameToken=new WeakMap();
const frameKey=id=>'r:'+id;
const isFrame=value=>typeof value==='string' && value.startsWith('cbt:snapshot:');

function writeValue(store,key,value,old) {
 if (!key.startsWith('s:')) return store.put(value,key);
 if (!value.snapshot || value.ids.length<128) {
  if (isFrame(old?.snapshot)) store.delete(frameKey(value.id));
  return store.put(value,key);
 }
 let token=frameToken.get(value.snapshot);
 if (!token || token!==old?.snapshot) {
  token='cbt:snapshot:'+crypto.randomUUID();
  store.put({token,value:value.snapshot},frameKey(value.id));
  frameToken.set(value.snapshot,token);
 }
 return store.put({...value,snapshot:token},key);
}

function unchanged(key,stored,cached) {
 if (!key.startsWith('s:') || !isFrame(stored?.snapshot)) return same(stored,cached);
 const token=cached?.snapshot && frameToken.get(cached.snapshot);
 return token===stored.snapshot && same(stored,{...cached,snapshot:token});
}

function readSnapshot(store, done, filter=()=>true) {
 const result = new Map(), frames = new Map();
 const cursor = store.openCursor();
 cursor.onsuccess = () => {
  const row = cursor.result;
  if (!row) return done(result);
  if (typeof row.key==='string' && row.key.startsWith('i:')) {
   row.continue('j:');
   return;
  }
  if (row.key.startsWith('r:')) {
   frames.set(row.key,row.value);
  } else if (filter(row.key)) {
   const value=row.value;
   if (row.key.startsWith('s:') && isFrame(value.snapshot)) {
    const frame=frames.get(frameKey(value.id));
    if (!frame || frame.token!==value.snapshot || !plain(frame.value)) {
     store.transaction.abort();
     return;
    }
    value.snapshot=frame.value;
    frameToken.set(frame.value,frame.token);
   }
   result.set(row.key,value);
  }
  row.continue();
 };
}

function freshRecords(filter) {
 if (!db) return Promise.resolve(new Map([...records].filter(([k]) => !filter || filter(k))));
 return new Promise((resolve,reject) => {
  const tx = db.transaction('items');
  let snapshot;
  readSnapshot(tx.objectStore('items'), map => { snapshot = map; }, filter);
  tx.oncomplete = () => resolve(prepareBanks(snapshot));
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
   for (const [key,value] of items) {
    if (key.startsWith('b:')) {aliasCache=null;pendingMedia.delete(value);}
    records.set(key,value);
   }
   resolve();
  };
  try { stageBankMedia(store,items); }
  catch(error) { tx.abort(); reject(error); return; }
  for (const [key,value] of items) {
   if (key.startsWith('s:')) required.add(value.bank);
   if (key === 'active' && value) required.add('s:' + value);
   const read = store.get(key);
   read.onsuccess = () => {
    if (conflict) return;
    if (!['active','last'].includes(key) && !unchanged(key,read.result,records.get(key))) return cancel();
    try { writeValue(store,key,value,read.result); } catch (e) { reject(e); tx.abort(); }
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
   collectUnusedMedia(store,snapshot,actual);
   for (const key of actual.keys()) {
    if (key.startsWith('s:')) store.delete(frameKey(actual.get(key).id));
    store.delete(key);
    snapshot.delete(key);
   }
  });
 });
 await prepareBanks(records);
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
