const digest=async bytes=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),v=>v.toString(16).padStart(2,'0')).join('');
function insist(ok,msg){if(!ok)throw Error(msg)}
const dataURL=blob=>new Promise((resolve,reject)=>{let reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(blob)});
const plain=x=>x&&typeof x==='object'&&!Array.isArray(x);
function auditAllowsStudy(q){
 const a=q.sourceReviewAudit;
 if(a===undefined)return !q.provenance?.reviewPolicy; // Previously reviewed format-1 banks remain compatible.
 if(!plain(a)||a.schema!==1||a.automaticApproval!==false||!/^([0-9a-f]{64})$/.test(a.fingerprint)||a.reviewFingerprint!==a.fingerprint)return false;
 if(a.sourceCompared!==true||a.boundariesChecked!==true||a.answerOwnershipChecked!==true||typeof a.reviewer!=='string'||!a.reviewer.trim())return false;
 const isSelf=q.type!=='choice'&&q.answer?.kind==='self';
 if(isSelf){if(q.answer.ids.length!==0||a.reviewedAnswer!=='self'||a.requiredExplanation!==true)return false;}
 else if(q.answer?.kind!=='single'||q.answer.ids.length!==1||q.answer.ids[0]!==a.reviewedAnswer)return false;
 if(!q.images?.length||typeof a.requiredExplanation!=='boolean'||(a.requiredExplanation&&!q.explanations?.length)||(!a.requiredExplanation&&!a.explanationAbsenceEvidence))return false;
 if(JSON.stringify(q.images)!==JSON.stringify(a.images)||JSON.stringify(q.explanations)!==JSON.stringify(a.explanations))return false;
 if(!plain(a.sourceHashes)||!Object.keys(a.sourceHashes).length||!plain(a.imageHashes)||![...q.images,...q.explanations].every(p=>/^[0-9a-f]{64}$/.test(a.imageHashes[p])))return false;
 if(!Array.isArray(a.warningCodes)||!Array.isArray(a.resolutions))return false;
 if(!['qualityWarnings','continuationWarnings','artifactWarnings'].every(k=>Array.isArray(a[k])))return false;
 const codes=[...a.qualityWarnings,...a.continuationWarnings,...a.artifactWarnings].map(w=>w.code||'continuation:'+(w.reasons||['unspecified']).join(','));
 if(a.answerAudit?.acceptedValue==null)codes.push('answer-not-accepted');
 if(!codes.every(c=>a.warningCodes.includes(c)))return false;
 return a.warningCodes.every(code=>a.resolutions.filter(r=>r.code===code&&r.outcome==='source-verified'&&typeof r.reason==='string'&&r.reason.trim()).length===1);
}
const studyEligible=q=>q.status==='ready'&&auditAllowsStudy(q);
const isPng=bytes=>bytes && [137,80,78,71,13,10,26,10].every((v,i)=>bytes[i]===v);

async function batched(items,fn,batchSize=16) {
 for (let i=0;i<items.length;i+=batchSize) {
  await Promise.all(items.slice(i,i+batchSize).map(fn));
 }
}

async function readBank(blob) {
 insist(blob.size<=240*1024**2,'문제은행은 240 MB 이하로 나눠 주세요.');
 const bytes=new Uint8Array(await blob.arrayBuffer());
 const view=new DataView(bytes.buffer), files=new Map(), decoder=new TextDecoder('utf-8',{fatal:true});
 let pos=0;
 while (pos+30<=bytes.length && view.getUint32(pos,true)===0x04034b50) {
  insist((view.getUint16(pos+6,true)&9)===0 && view.getUint16(pos+8,true)===0,
   '변환기의 무압축 ZIP 형식이 필요합니다.');
  const len=view.getUint32(pos+18,true), n=view.getUint16(pos+26,true);
  const start=pos+30+n+view.getUint16(pos+28,true);
  const name=decoder.decode(bytes.subarray(pos+30,pos+30+n));
  insist(n && !files.has(name) && len===view.getUint32(pos+22,true) && start+len<=bytes.length,'ZIP 항목 손상');
  files.set(name,bytes.subarray(start,start+len));
  pos=start+len;
 }
 insist(bytes.length>=22 && view.getUint32(bytes.length-22,true)===0x06054b50 &&
  view.getUint32(bytes.length-6,true)===pos && files.size===view.getUint16(bytes.length-12,true),'ZIP 종료 정보 손상');
 const meta=files.get('bank.json');
 insist(meta && decoder.decode(files.get('bank.sha256'))===await digest(meta),'문제은행 메타데이터 무결성 오류');
 const bank=JSON.parse(decoder.decode(meta));
 insist(!Object.hasOwn(bank,'images'),'문제은행에 중복된 이미지 정보가 있습니다.');
 checkBank(bank);
 const entries=Object.entries(bank.hashes);
 insist(files.size===entries.length+2,'등록되지 않은 ZIP 항목이 있습니다.');
 const separate=db && blob.size>INLINE_LIMIT;
 const blobs=new Map();
 if (!separate) bank.images={};
 await batched(entries,async ([name,hash])=>{
  const img=files.get(name);
  insist(isPng(img) && await digest(img)===hash,'이미지 무결성 오류');
  const file=new Blob([img],{type:'image/png'});
  if (separate) blobs.set(hash,file);
  else bank.images[name]=await dataURL(file);
 });
 if (separate) pendingMedia.set(bank,blobs);
 return bank;
}
function checkBank(b){
 insist(b.format===1&&typeof b.id==='string'&&Number.isSafeInteger(b.version)&&b.version>0&&Array.isArray(b.questions)&&plain(b.hashes),'지원하지 않는 문제은행');
 insist(b.id.trim() && typeof b.title==='string' && b.questions.length>0 &&
  Object.entries(b.hashes).every(([name,hash])=>/^images\/[\w-]+\.png$/.test(name) && /^[a-f0-9]{64}$/.test(hash)),
  '문제은행 제목, ID 또는 이미지 목록 오류');
 let ids=new Set();
 for(const q of b.questions){
 insist(typeof q.id==='string'&&q.id.length>0&&!Object.hasOwn(Object.prototype,q.id)&&!ids.has(q.id)&&Number.isSafeInteger(q.rev)&&q.rev>0&&['choice','written','calculation'].includes(q.type)&&['ready','review','extracted'].includes(q.status),'문항 형식 오류');ids.add(q.id);
 insist(Array.isArray(q.images)&&q.images.length&&Array.isArray(q.explanations)&&[...q.images,...q.explanations].every(p=>Object.hasOwn(b.hashes,p)),'이미지 목록 오류');
 insist(Array.isArray(q.options)&&q.options.every(Number.isInteger)&&new Set(q.options).size===q.options.length,'선택지 형식 오류');
 const a=q.answer;insist(a&&['single','multiple','all','none','unknown','self'].includes(a.kind)&&Array.isArray(a.ids)&&a.ids.every(i=>q.options.includes(i)),'정답 형식 오류');
 if(['all','none','self'].includes(a.kind))insist(a.ids.length===0,'정답 유형과 정답 번호가 다릅니다.');
 if(q.sourceReviewAudit!==undefined||q.provenance?.reviewPolicy){insist(auditAllowsStudy(q),'현재 추출 결과에 대한 원본 재검수 또는 오류 해소 근거가 없습니다.');insist([...q.images,...q.explanations].every(p=>q.sourceReviewAudit.imageHashes[p]===b.hashes[p]),'검수 이미지와 내보낸 이미지가 다릅니다.');}
 if(q.status==='ready'){insist(Number.isSafeInteger(a.page)&&a.page>0&&a.kind!=='unknown'&&(q.type==='choice'?(q.options.length>=2&&(['all','none'].includes(a.kind)||(a.kind==='single'&&a.ids.length===1)||(a.kind==='multiple'&&a.ids.length>0&&new Set(a.ids).size===a.ids.length))):(a.kind==='self'&&q.explanations.length)),'검증 완료 문항에 출처 또는 정답 누락')}
 }}

