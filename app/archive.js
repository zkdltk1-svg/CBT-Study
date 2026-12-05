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
async function readBank(blob){
 insist(blob.size<=240*1024**2,'문제은행은 240 MB 이하로 나눠 주세요.');
 const bytes=new Uint8Array(await blob.arrayBuffer()), v=new DataView(bytes.buffer), files=new Map(), dec=new TextDecoder();
 let pos=0;
 while(pos+30<=bytes.length&&v.getUint32(pos,true)===0x04034b50){
  insist((v.getUint16(pos+6,true)&9)===0&&v.getUint16(pos+8,true)===0,'변환기의 무압축 ZIP 형식이 필요합니다.');
  let len=v.getUint32(pos+18,true),n=v.getUint16(pos+26,true),start=pos+30+n+v.getUint16(pos+28,true),name=dec.decode(bytes.slice(pos+30,pos+30+n));
  insist(!files.has(name)&&start+len<=bytes.length,'ZIP 항목 손상');files.set(name,bytes.subarray(start,start+len));pos=start+len;
 }
 insist(bytes.length>=22&&v.getUint32(bytes.length-22,true)===0x06054b50&&v.getUint32(bytes.length-6,true)===pos&&files.size===v.getUint16(bytes.length-12,true),'ZIP 종료 정보 손상');
 let meta=files.get('bank.json');insist(meta&&dec.decode(files.get('bank.sha256'))===await digest(meta),'문제은행 메타데이터 무결성 오류');
 let b=JSON.parse(dec.decode(meta));checkBank(b);b.images={};
 for(const [name,hash] of Object.entries(b.hashes)){
 let img=files.get(name);insist(/^images\/[\w-]+\.png$/.test(name)&&img&&img[0]===137&&await digest(img)===hash,'이미지 무결성 오류');b.images[name]=await dataURL(new Blob([img],{type:'image/png'}));
 }return b;
}
function checkBank(b){
 insist(b.format===1&&typeof b.id==='string'&&Number.isSafeInteger(b.version)&&b.version>0&&Array.isArray(b.questions)&&plain(b.hashes),'지원하지 않는 문제은행');
 let ids=new Set();
 for(const q of b.questions){
 insist(typeof q.id==='string'&&!ids.has(q.id)&&Number.isSafeInteger(q.rev)&&q.rev>0&&['choice','written','calculation'].includes(q.type)&&['ready','review','extracted'].includes(q.status),'문항 형식 오류');ids.add(q.id);
 insist(Array.isArray(q.images)&&q.images.length&&Array.isArray(q.explanations)&&[...q.images,...q.explanations].every(p=>Object.hasOwn(b.hashes,p)),'이미지 목록 오류');
 insist(Array.isArray(q.options)&&q.options.every(Number.isInteger)&&new Set(q.options).size===q.options.length,'선택지 형식 오류');
 const a=q.answer;insist(a&&['single','multiple','all','none','unknown','self'].includes(a.kind)&&Array.isArray(a.ids)&&a.ids.every(i=>q.options.includes(i)),'정답 형식 오류');
 if(q.sourceReviewAudit!==undefined||q.provenance?.reviewPolicy){insist(auditAllowsStudy(q),'현재 추출 결과에 대한 원본 재검수 또는 오류 해소 근거가 없습니다.');insist([...q.images,...q.explanations].every(p=>q.sourceReviewAudit.imageHashes[p]===b.hashes[p]),'검수 이미지와 내보낸 이미지가 다릅니다.');}
 if(q.status==='ready'){insist(a.page>0&&a.kind!=='unknown'&&(q.type==='choice'?(q.options.length>=2&&(['all','none'].includes(a.kind)||(a.kind==='single'&&a.ids.length===1)||(a.kind==='multiple'&&a.ids.length>0&&new Set(a.ids).size===a.ids.length))):(a.kind==='self'&&q.explanations.length)),'검증 완료 문항에 출처 또는 정답 누락')}
 }}

