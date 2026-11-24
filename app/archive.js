const digest=async bytes=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),v=>v.toString(16).padStart(2,'0')).join('');
function insist(ok,msg){if(!ok)throw Error(msg)}
const dataURL=blob=>new Promise((resolve,reject)=>{let reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=reject;reader.readAsDataURL(blob)});
const plain=x=>x&&typeof x==='object'&&!Array.isArray(x);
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
 if(q.status==='ready'){insist(a.page>0&&a.kind!=='unknown'&&(q.type==='choice'?(q.options.length>=2&&(['all','none'].includes(a.kind)||(['single','multiple'].includes(a.kind)&&a.ids.length>0))):(a.kind==='self'&&q.explanations.length)),'검증 완료 문항에 출처 또는 정답 누락')}
 }}

