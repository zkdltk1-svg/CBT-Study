'use strict';

// Fixed size ASCII header, UTF-8 manifest and one unmodified PNG per digest.
// The manifest binds every file's length and SHA-256, including all bank references.
const BACKUP_MAGIC='CBT2\n';
const BACKUP_HEADER=81;
const MAX_MANIFEST=128*1024**2;

async function backupSnapshot(full) {
 if (!full || !db) return {snapshot:await freshRecords(),assets:new Map()};
 return new Promise((resolve,reject)=>{
  const tx=db.transaction('items'), store=tx.objectStore('items');
  const range=IDBKeyRange.bound('i:','j:',false,true);
  const keys=store.getAllKeys(range), values=store.getAll(range);
  let snapshot;
  readSnapshot(store,result=>{snapshot=result});
  tx.onabort=()=>reject(tx.error || Error('백업용 이미지 읽기 실패'));
  tx.oncomplete=()=>{
   const assets=new Map(keys.result.map((key,i)=>[key.slice(2),values.result[i]]));
   resolve({snapshot,assets});
  };
 });
}

async function binaryBackup(rows,assets) {
 const files=new Map(), saved=[];
 for (const [key,value] of rows) {
  if (!key.startsWith('b:')) {
   saved.push([key,value]);
   continue;
  }
  saved.push([key,manifestOf(value)]);
  const entries=Object.entries(value.hashes);
  await batched(entries,async ([name,hash])=>{
   if (files.has(hash)) return;
   const blob=usesMedia(value)?await verifyImage(assets.get(hash),hash):await inlineBlob(value,name);
   files.set(hash,blob);
  });
 }
 const list=[...files.keys()].sort().map(hash=>[hash,files.get(hash).size]);
 const manifest=new TextEncoder().encode(JSON.stringify({format:2,rows:saved,assets:list}));
 insist(manifest.length<=MAX_MANIFEST,'백업 목록이 너무 큽니다. 기록 백업도 별도로 보관하세요.');
 const header=BACKUP_MAGIC+String(manifest.length).padStart(10,'0')+'\n'+await digest(manifest)+'\n';
 return new Blob([header,manifest,...list.map(([hash])=>files.get(hash))],{type:'application/octet-stream'});
}

async function readBinaryBackup(file) {
 const header=await file.slice(0,BACKUP_HEADER).text();
 const match=header.match(/^CBT2\n(\d{10})\n([a-f0-9]{64})\n$/);
 insist(match && Number(match[1])<=MAX_MANIFEST,'지원하지 않는 백업 헤더');
 let offset=BACKUP_HEADER+Number(match[1]);
 const bytes=await file.slice(BACKUP_HEADER,offset).arrayBuffer();
 insist(await digest(bytes)===match[2],'백업 목록이 손상되었습니다.');
 const pack=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));
 insist(pack.format===2 && Array.isArray(pack.rows) && Array.isArray(pack.assets),'지원하지 않는 백업 형식');
 const files=new Map(), required=new Set();
 for (const [key,bank] of pack.rows) if (key.startsWith('b:')) {
  insist(!Object.hasOwn(bank,'images'),'중복된 이미지 목록입니다.');
  checkBank(bank);
  for (const hash of Object.values(bank.hashes)) required.add(hash);
 }
 for (const [hash,size] of pack.assets) {
  insist(required.has(hash) && !files.has(hash) && Number.isSafeInteger(size) && size>8 &&
    size<=240*1024**2 && offset+size<=file.size,'이미지 길이 또는 목록이 올바르지 않습니다.');
  files.set(hash,file.slice(offset,offset+size,'image/png'));
  offset+=size;
 }
 insist(files.size===required.size && offset===file.size,'백업 이미지가 누락되었거나 파일 끝이 다릅니다.');
 await batched([...files],async ([hash,blob])=>{
  files.set(hash,await verifyImage(blob,hash,true));
 });
 for (const [key,bank] of pack.rows) if (key.startsWith('b:')) pendingMedia.set(bank,files);
 return pack.rows;
}
