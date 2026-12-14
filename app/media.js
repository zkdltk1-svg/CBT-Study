'use strict';

// Old format-1 rows keep their data URLs until an explicit, atomic optimization.
// New large banks reference immutable PNG blobs by the hash already in bank.json.
const INLINE_LIMIT = 2*1024**2;
const pendingMedia = new WeakMap();
const usesMedia = bank=>!bank.images;
const imageKey = hash=>'i:'+hash;
const objectUrls = new Map();
let mediaGeneration=0;
let screenImages=[];

function releaseImages() {
 mediaGeneration++;
 screenImages=[];
 for (const value of objectUrls.values()) if (value.url) URL.revokeObjectURL(value.url);
 objectUrls.clear();
}

async function verifyImage(blob,hash,copy=false) {
 insist(blob instanceof Blob && blob.size>8,'이미지를 읽을 수 없습니다.');
 const bytes=new Uint8Array(await blob.arrayBuffer());
 insist(isPng(bytes) && await digest(bytes)===hash,'문제은행 이미지 검증에 실패했습니다.');
 // File.slice() can still refer to a temporary download. Materialize its bytes
 // before the first database write, while keeping memory bounded by batch size.
 return copy ? new Blob([bytes],{type:'image/png'}) : blob;
}

async function inlineBlob(bank,name) {
 const input=bank.images?.[name];
 insist(typeof input==='string' && input.startsWith('data:image/png;base64,'),'잘못된 백업 이미지입니다.');
 return verifyImage(await (await fetch(input)).blob(),bank.hashes[name]);
}

async function convertMedia(bank) {
 const blobs=new Map();
 for (const [name,hash] of Object.entries(bank.hashes)) {
  const image=await inlineBlob(bank,name);
  blobs.set(hash,image);
 }
 const meta=manifestOf(bank);
 pendingMedia.set(meta,blobs);
 await verifyEdition(meta);
 return meta;
}

async function optimizeStorage() {
 const source=await freshRecords();
 const banksToConvert=[...source].filter(([k,b])=>k.startsWith('b:') && !usesMedia(b) &&
  Object.values(b.images).reduce((n,s)=>n+s.length,0)>INLINE_LIMIT);
 if (!banksToConvert.length) { msg('최적화할 대형 문제은행이 없습니다.'); return; }
 if (!confirm('이전 방식으로 저장된 문제은행 '+banksToConvert.length+
    '개를 최적화할까요?\n먼저 전체 백업을 보관하세요. 문항과 기록을 유지하며 이미지가 모두 검증된 뒤 저장합니다.')) return;
 const updates=[];
 for (const [key,b] of banksToConvert) {
  msg('이미지를 확인하고 있습니다 · '+(updates.length+1)+' / '+banksToConvert.length);
  updates.push([key,await convertMedia(b)]);
 }
 records=source;
 await commit(updates);
 home();
 msg('이미지 최적화 완료 · 문제은행 '+updates.length+'개');
}

function stageBankMedia(store,items) {
 const written=new Set();
 for (const [key,value] of items) {
  if (!key.startsWith('b:') || !usesMedia(value)) continue;
  const blobs=pendingMedia.get(value);
  insist(blobs,'이미지가 없는 문제은행은 저장할 수 없습니다.');
  for (const hash of Object.values(value.hashes)) {
   if (written.has(hash)) continue;
   const blob=blobs.get(hash);
   insist(blob instanceof Blob,'저장할 이미지가 누락됐습니다.');
   store.put(blob,imageKey(hash));
   written.add(hash);
  }
 }
}

function collectUnusedMedia(store,snapshot,removed) {
 const unused=new Set();
 for (const [key,v] of removed) {
  if (key.startsWith('b:') && usesMedia(v)) for (const h of Object.values(v.hashes)) unused.add(h);
 }
 if (!unused.size) return;
 for (const [key,v] of snapshot) {
  if (key.startsWith('b:') && !removed.has(key) && usesMedia(v)) {
   for (const h of Object.values(v.hashes)) unused.delete(h);
  }
 }
 for (const hash of unused) store.delete(imageKey(hash));
}

function readMedia(hash) {
 return new Promise((resolve,reject)=>{
  const req=db.transaction('items').objectStore('items').get(imageKey(hash));
  req.onerror=()=>reject(req.error);
  req.onsuccess=()=>resolve(req.result);
 });
}

function urlFor(hash) {
 let cached=objectUrls.get(hash);
 if (cached) return cached.promise;
 cached={};
 cached.promise=(async()=>{
  const blob=await verifyImage(await readMedia(hash),hash);
  if (objectUrls.get(hash)!==cached) return '';
  cached.url=URL.createObjectURL(blob);
  return cached.url;
 })().catch(error=>{
  if (objectUrls.get(hash)===cached) objectUrls.delete(hash);
  throw error;
 });
 objectUrls.set(hash,cached);
 return cached.promise;
}

function beginQuestion(bank,session) {
 mediaGeneration++;
 screenImages=[];
 if (!usesMedia(bank)) {
  if (objectUrls.size) releaseImages();
  return;
 }
 const keep=new Set();
 const index=questionIndex(bank).byId;
 const siblings=[];
 for (const i of [session.index,session.index+1,session.index-1]) {
  const q=index.get(session.ids[i]);
  if (!q) continue;
  for (const name of q.images) {
   const hash=bank.hashes[name];
   keep.add(hash);
   if (i!==session.index) siblings.push(hash);
  }
  if (i===session.index && (session.done || (session.mode==='study' && session.results[q.id]))) {
   for (const name of q.explanations) keep.add(bank.hashes[name]);
  }
 }
 for (const [hash,value] of objectUrls) {
  if (keep.has(hash)) continue;
  if (value.url) URL.revokeObjectURL(value.url);
  objectUrls.delete(hash);
 }
 // Only neighbouring questions are preloaded. Explanations wait until grading.
 for (const hash of siblings) urlFor(hash).catch(()=>{});
}

function setImageSource(image,bank,name) {
 if (!usesMedia(bank)) {
  image.src=bank.images[name];
  return;
 }
 const generation=mediaGeneration;
 const promise=urlFor(bank.hashes[name]).then(url=>{
  if (url && generation===mediaGeneration) image.src=url;
 }).catch(()=>{
  if (generation!==mediaGeneration) return;
  image.alt='이미지 확인 실패 · 전체 백업 또는 원래 ZIP을 확인하세요.';
  msg(image.alt,true);
 });
 screenImages.push(promise);
}

function picture(parent,b,path,alt,zoomPct=100,groupPaths=null) {
 const im=E('img','','question');
 setImageSource(im,b,path);
 im.alt=alt;
 im.tabIndex=0;
 im.style.width=clampZoom(zoomPct)+'%';
 im.style.maxWidth='100%';
 im.style.height='auto';
 const paths=Array.isArray(groupPaths)&&groupPaths.length?groupPaths:[path];
 im.onclick=async()=>{
  const imgs=paths.map(p=>{
   const z=E('img');
   setImageSource(z,b,p);
   z.alt=alt;
   z.title='클릭하여 닫기';
   z.onclick=()=>zoom.close();
   return z;
  });
  zoomBody.replaceChildren(...imgs);
  zoomBody.scrollTop=0;
  zoom.showModal();
  const idx=paths.indexOf(path);
  if (idx>0 && typeof imgs[idx]?.scrollIntoView==='function') {
   await Promise.all(screenImages);
   await Promise.allSettled(imgs.map(i=>i.decode()));
   if (zoom.open) imgs[idx].scrollIntoView({block:'start'});
  }
 };
 im.onkeydown=e=>{if(e.key==='Enter')im.click()};
 parent.append(im);
}

if (typeof addEventListener==='function') {
 addEventListener('pagehide',releaseImages);
 addEventListener('pageshow',event=>{if(event.persisted && !homeShown && active()) show()});
}
