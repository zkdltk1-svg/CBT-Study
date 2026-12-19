// Run the production controllers with a small in-memory DOM/storage adapter.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {webcrypto} from 'node:crypto';
class Element {
 constructor(tag){this.tagName=tag.toUpperCase();this.children=[];this.dataset={};this.style={};this.validity={valid:true};this.value='';this.textContent=''}
 setAttribute(name,value){this[name]=String(value)}
 append(...items){this.children.push(...items)}
 replaceChildren(...items){this.children=items}
 click(){if(!this.disabled)return this.onclick?.()}
}
const nodes=new Map(),get=key=>{if(!nodes.has(key))nodes.set(key,new Element('div'));return nodes.get(key)};
const document={querySelector:get,createElement:t=>new Element(t),addEventListener(){}};
let disk=new Map(),fail=false,downloads=[],dialogs=[];
class Reader{async readAsDataURL(b){this.result='data:'+b.type+';base64,'+Buffer.from(await b.arrayBuffer()).toString('base64');this.onload()}}
const ctx=vm.createContext({document,TextDecoder,TextEncoder,Blob,FileReader:Reader,fetch,structuredClone,crypto:webcrypto,console,navigator:{},confirm:msg=>{dialogs.push(msg);return true},setInterval(){},setTimeout(){},URL,Date,bridge:{
 load:()=>new Map(structuredClone([...disk])),
 save(items){if(fail)throw new DOMException('full','QuotaExceededError');for(const [k,v] of items)disk.set(k,structuredClone(v))},
 download:(name,b)=>downloads.push(b)
}});
const exec=s=>vm.runInContext(s,ctx);
for(const f of ['archive.js','exam-rules.js','taxonomy.js','identity.js','media.js','storage.js','binary-backup.js','transfer.js','learning.js','session.js','dashboard.js','library.js','app.js']){
 let source=fs.readFileSync('app/'+f,'utf8');if(f==='app.js')source=source.slice(0,source.lastIndexOf('run(async()=>{await openDB()'));exec(source)
}
exec('commit=async items=>{bridge.save(items);for(let [k,v] of items)records.set(k,v)};download=(name,b)=>bridge.download(name,b);home()');
function walk(n){return [n,...n.children.flatMap(walk)]}
const tree=()=>walk(get('#view'));
async function click(t){let n=tree().find(n=>n.tagName==='BUTTON'&&n.textContent===t);assert.ok(n,t);await n.click();await exec('queue')}
function bookmarkControl() {
 const buttons = [get('#studyHeaderSlot'),get('#view')].flatMap(walk)
  .filter(node => node.tagName === 'BUTTON' &&
   (node.dataset.action === 'toggle-bookmark' || /^[☆★] 북마크$/.test(node.textContent)));
 assert.equal(buttons.length,1,'one persistent bookmark control');
 return buttons[0];
}
async function toggleBookmark() {
 await bookmarkControl().click();
 await exec('queue');
}
async function load(path){ctx.file=new Blob([fs.readFileSync(path)]);await exec('loadZip(file)')}
await load('app/sample.zip');await load('app/sample.zip');assert.equal(exec("all('b:').length"),1);assert.match(dialogs.at(-1),/중복 1/);
await click('학습 시작');await click('1번');await click('정답 확인');assert.equal(exec("active().results['demo-1']"),'오답');await toggleBookmark();await click('다음 →');await click('3번');await click('정답 확인');await click('다음 →');await click('원문 답안 확인');await click('자기 채점 · 정답');await click('제출하기');
assert.equal(exec("active().results['demo-3']"),'정답');exec('home()');
const wrongSubset=tree().find(n=>n.dataset.subset==='wrong');wrongSubset.checked=true;wrongSubset.onchange();await click('학습 시작');assert.equal(exec('active().ids.length'),1);assert.equal(exec('active().ids[0]'),'demo-1');
exec('home()');await click('모의시험 시작');assert.equal(exec('active().ids.length'),2);await click('2번');await click('다음 →');assert.ok(!tree().some(n=>n.className?.split(' ').some(c=>['exp-box','answer-correct','answer-wrong'].includes(c))));exec("records=bridge.load();current=records.get('active');show()");assert.equal(exec('active().index'),1);assert.equal(exec("active().answers['demo-1']"),2);
await exec('change(s=>s.deadline=Date.now()-1)');await exec('clock()');assert.ok(exec('active().done'));assert.equal(exec("active().results['demo-2']"),'미응답');
await exec('backup(true)');let saved=downloads.at(-1);disk.clear();exec('records=bridge.load();home()');ctx.saved=saved;await exec('restore(saved)');assert.equal(exec("all('s:').length"),3);await exec('restore(saved)');assert.equal(exec("all('s:').length"),3);
ctx.bad=new Blob(['{"format":1,"sha256":"x","payload":"[]"}']);await assert.rejects(exec('restore(bad)'));
let broken=Buffer.from(fs.readFileSync('app/sample.zip'));broken[150]^=1;ctx.bad=new Blob([broken]);await assert.rejects(exec('readBank(bad)'));
fail=true;await assert.rejects(exec('commit([["last",999]])'));assert.notEqual(exec("records.get('last')"),999);fail=false;
let prior=exec("all('b:')[0]");let updated=structuredClone(prior);updated.version++;updated.questions[0].answer.ids=[1];updated.questions[0].rev++;ctx.up=updated;await exec('merge([[bankKey(up),up]])');assert.equal(exec("all('s:').find(s=>s.mode==='exam').results['demo-1']"),'정답');assert.equal(exec("all('s:').find(s=>s.mode==='exam').snapshot['demo-1'].answer.ids[0]"),2);
ctx.conflict={...updated,title:'충돌'};await assert.rejects(exec('merge([[bankKey(conflict),conflict]])'));
for(const f of ['private/work/choice.zip','private/work/written.zip'])if(fs.existsSync(f))await load(f);
console.log('PASS ZIP/hash, duplicate, study, self-grade, wrong review, bookmark, exam concealment, resume, expiration, blank, full backup, restore, conflicts, quota adapter, historical snapshots.');

// Synthetic source-bound reviews. No fixture here is a real source approval.
ctx.audited=structuredClone(prior);
exec(`audited.questions=audited.questions.slice(0,1);const aq=audited.questions[0];
 aq.answer={kind:'single',ids:[2],page:1};aq.status='ready';
 aq.provenance={reviewPolicy:'source-bound-v1'};
 aq.sourceReviewAudit={schema:1,fingerprint:'a'.repeat(64),reviewFingerprint:'a'.repeat(64),
 automaticApproval:false,reviewedAnswer:2,requiredExplanation:true,sourceCompared:true,
 boundariesChecked:true,answerOwnershipChecked:true,reviewer:'SYNTHETIC TEST ONLY',
 sourceHashes:{'source.png':'b'.repeat(64)},imageHashes:audited.hashes,
 images:aq.images,explanations:aq.explanations,answerAudit:{acceptedValue:null},
 qualityWarnings:[{code:'answer-glyph-disagreement'}],continuationWarnings:[],artifactWarnings:[],
 warningCodes:['answer-glyph-disagreement','answer-not-accepted'],resolutions:[]};`);
assert.throws(()=>exec('checkBank(audited)'),/재검수/);
assert.equal(exec('studyEligible(aq)'),false);
assert.equal(exec('grade(aq,2)'),'채점 제외');
exec("aq.sourceReviewAudit.resolutions=aq.sourceReviewAudit.warningCodes.map(code=>({code,outcome:'source-verified',reason:'synthetic explicit source check'}))");
exec('checkBank(audited)');assert.equal(exec('studyEligible(aq)'),true);assert.equal(exec('grade(aq,2)'),'정답');
exec('aq.answer.ids=[3]');assert.throws(()=>exec('checkBank(audited)'));assert.equal(exec('grade(aq,3)'),'채점 제외');
exec('aq.answer.ids=[2];const savedExp=aq.explanations;aq.explanations=[]');assert.throws(()=>exec('checkBank(audited)'));
exec("aq.sourceReviewAudit.requiredExplanation=false;aq.sourceReviewAudit.explanationAbsenceEvidence='synthetic source absence';aq.sourceReviewAudit.explanations=[]");
exec('checkBank(audited)');assert.equal(exec('grade(aq,2)'),'정답');
exec('delete aq.sourceReviewAudit');assert.throws(()=>exec('checkBank(audited)'));assert.equal(exec('studyEligible(aq)'),false);
console.log('PASS source-bound review, unresolved grading exclusion, image requirement, explicit absence and legacy compatibility.');

// Synthetic source-bound practical (written/calculation self-grade) review + post-exam self-grading.
ctx.practical=structuredClone(prior);
exec(`practical.id='demo-practical';practical.title='실기 합성 시험';
 practical.questions=practical.questions.slice(2,3);const pq=practical.questions[0];
 pq.id='prac-1';pq.type='written';pq.options=[];pq.answer={kind:'self',ids:[],page:1};pq.status='ready';
 pq.provenance={reviewPolicy:'source-bound-v1'};
 pq.sourceReviewAudit={schema:1,fingerprint:'c'.repeat(64),reviewFingerprint:'c'.repeat(64),
 automaticApproval:false,reviewedAnswer:'self',requiredExplanation:true,sourceCompared:true,
 boundariesChecked:true,answerOwnershipChecked:true,reviewer:'SYNTHETIC TEST ONLY',
 sourceHashes:{'source.jpg':'d'.repeat(64)},imageHashes:practical.hashes,
 images:pq.images,explanations:pq.explanations,answerAudit:{acceptedValue:'self'},
 qualityWarnings:[],continuationWarnings:[],artifactWarnings:[],
 warningCodes:[],resolutions:[]};`);
exec('checkBank(practical)');assert.equal(exec('studyEligible(pq)'),true);
exec('pq.sourceReviewAudit.requiredExplanation=false');assert.throws(()=>exec('checkBank(practical)'));
exec("pq.sourceReviewAudit.requiredExplanation=true;pq.sourceReviewAudit.reviewedAnswer=1");assert.throws(()=>exec('checkBank(practical)'));
exec("pq.sourceReviewAudit.reviewedAnswer='self';pq.answer.ids=[1]");assert.throws(()=>exec('checkBank(practical)'));
exec("pq.answer.ids=[];pq.explanations=[]");assert.throws(()=>exec('checkBank(practical)'));
exec("pq.explanations=pq.sourceReviewAudit.explanations.slice()");
exec('checkBank(practical)');
await exec('merge([[bankKey(practical),practical]])');
exec("selected=practical.id;home()");
await click('모의시험 시작');
assert.ok(!tree().some(n=>n.className?.split(' ').some(c=>['exp-box','answer-correct','answer-wrong'].includes(c))));
await click('제출하기');
assert.ok(exec('active().done'));
assert.equal(exec("active().results['prac-1']"),'미응답');
await click('자기 채점 · 정답');
assert.equal(exec("active().results['prac-1']"),'정답');
await click('자기 채점 · 오답');
assert.equal(exec("active().results['prac-1']"),'오답');
console.log('PASS source-bound practical self-grade audit and post-exam self-grading.');

// Synthetic multi-ZIP import, duplicate progress preservation, bad ZIP feedback, and written vs practical separation.
async function makeSyntheticZip(bankObj,pngBytesByPath){
 const enc=new TextEncoder();
 const meta=Buffer.from(JSON.stringify(bankObj),'utf8');
 const metaHash=Buffer.from(Array.from(new Uint8Array(await webcrypto.subtle.digest('SHA-256',meta)),v=>v.toString(16).padStart(2,'0')).join(''),'utf8');
 const entries=[['bank.json',meta],['bank.sha256',metaHash],...Object.entries(pngBytesByPath).map(([k,v])=>[k,Buffer.from(v)])];
 const parts=[];let offset=0;
 for(const [name,data] of entries){
  const nameBuf=Buffer.from(name,'utf8');
  const hdr=Buffer.alloc(30+nameBuf.length);
  hdr.writeUInt32LE(0x04034b50,0);
  hdr.writeUInt32LE(data.length,18);
  hdr.writeUInt32LE(data.length,22);
  hdr.writeUInt16LE(nameBuf.length,26);
  nameBuf.copy(hdr,30);
  parts.push(hdr,data);
  offset+=hdr.length+data.length;
 }
 const eocd=Buffer.alloc(22);
 eocd.writeUInt32LE(0x06054b50,0);
 eocd.writeUInt16LE(entries.length,8);
 eocd.writeUInt16LE(entries.length,10);
 eocd.writeUInt32LE(offset,16);
 parts.push(eocd);
 return new Blob([Buffer.concat(parts)]);
}
const samplePngBytes=Buffer.from(prior.images[prior.questions[0].images[0]].split(',')[1],'base64');
const samplePngHash=Array.from(new Uint8Array(await webcrypto.subtle.digest('SHA-256',samplePngBytes)),v=>v.toString(16).padStart(2,'0')).join('');
const writtenMulti={
 format:1,id:'multi-written',version:1,title:'다중 ZIP 필기',
 hashes:{'images/w1.png':samplePngHash,'images/w1e.png':samplePngHash},
 questions:[{
  id:'mw-1',number:1,year:2025,round:1,subject:'소방원론',page:1,bookPage:1,
  type:'choice',status:'ready',options:[1,2,3,4],
  images:['images/w1.png'],explanations:['images/w1e.png'],
  answer:{kind:'single',ids:[2],page:1},rev:1,text:'필기 합성 문항'
 }]
};
const practicalMulti={
 format:1,id:'multi-practical',version:1,title:'다중 ZIP 실기',
 hashes:{'images/p1.png':samplePngHash,'images/p1e.png':samplePngHash},
 questions:[{
  id:'mp-1',number:1,year:2025,round:1,subject:'소방시설의 설계 및 시공',page:2,bookPage:2,
  type:'written',status:'ready',options:[],
  images:['images/p1.png'],explanations:['images/p1e.png'],
  answer:{kind:'self',ids:[],page:2},rev:1,text:'실기 합성 문항'
 }]
};
const writtenZip=await makeSyntheticZip(writtenMulti,{'images/w1.png':samplePngBytes,'images/w1e.png':samplePngBytes});
const practicalZip=await makeSyntheticZip(practicalMulti,{'images/p1.png':samplePngBytes,'images/p1e.png':samplePngBytes});

ctx.multiZips=[writtenZip,practicalZip];
await exec('loadZips(multiZips)');
assert.equal(exec("banks().some(b=>b.id==='multi-written')"),true);
assert.equal(exec("banks().some(b=>b.id==='multi-practical')"),true);

// Duplicate re-import must preserve stored progress and notes.
exec("selected='multi-written';home()");
await click('학습 시작');
await click('2번');
await click('정답 확인');
assert.equal(exec("active().results['mw-1']"),'정답');
await toggleBookmark();
exec('home()');
const sessionsBefore=exec("all('s:').length");
const noteBefore=exec("records.get(noteKey('multi-written','mw-1'))");
ctx.dupZips=[writtenZip];
await exec('loadZips(dupZips)');
assert.match(dialogs.at(-1),/중복 1/);
assert.equal(exec("all('s:').length"),sessionsBefore);
assert.deepEqual(exec("records.get(noteKey('multi-written','mw-1'))"),noteBefore);

// Bad ZIP through run()/loadZips reports failure status without losing existing banks or progress.
const banksBeforeBad=exec("banks().length");
let corruptMulti=Buffer.from(await practicalZip.arrayBuffer());
corruptMulti[20]^=1;
ctx.badZip=new Blob([corruptMulti]);
await exec('run(()=>loadZips([badZip]))');
assert.match(get('#status').textContent,/처리 실패/);
assert.equal(exec("banks().length"),banksBeforeBad);
assert.deepEqual(exec("records.get(noteKey('multi-written','mw-1'))"),noteBefore);

// Written choice vs practical self-grade retain distinct behavior when both banks coexist.
exec("selected='multi-written';home()");
await click('학습 시작');
assert.ok(!tree().some(n=>n.tagName==='BUTTON'&&/^자기 채점/.test(n.textContent)));
await click('1번');
await click('정답 확인');
assert.equal(exec("active().results['mw-1']"),'오답');
assert.ok(!tree().some(n=>n.tagName==='BUTTON'&&/^자기 채점/.test(n.textContent)));

exec("selected='multi-practical';home()");
await click('학습 시작');
await click('원문 답안 확인');
assert.equal(exec("active().results['mp-1']"),'채점 제외');
await click('자기 채점 · 정답');
assert.equal(exec("active().results['mp-1']"),'정답');
exec("selected='multi-practical';home()");
await click('모의시험 시작');
const textarea=tree().find(n=>n.tagName==='TEXTAREA');
assert.ok(textarea);
await exec("change(t=>t.answers['mp-1']='합성 서술 답안')");
assert.ok(!tree().some(n=>n.className?.split(' ').some(c=>['exp-box','answer-correct','answer-wrong'].includes(c))));
await click('제출하기');
assert.equal(exec("active().results['mp-1']"),'채점 제외');
await click('자기 채점 · 오답');
assert.equal(exec("active().results['mp-1']"),'오답');
console.log('PASS multi-ZIP import, duplicate progress preservation, bad ZIP status, and written vs practical behavior.');

// A new bank selected twice is counted once, even before it exists in storage.
const repeatedBank={...writtenMulti,id:'batch-duplicate',certificate:'Batch duplicate fixture'};
const repeatedZip=await makeSyntheticZip(repeatedBank,{'images/w1.png':samplePngBytes,'images/w1e.png':samplePngBytes});
ctx.repeatedZip=repeatedZip;
await exec('loadZips([repeatedZip,repeatedZip])');
const duplicateSummary=dialogs.at(-1);

// A damaged file at the front of a batch must leave the valid file importable.
const validBank={...writtenMulti,id:'batch-valid',certificate:'Batch valid fixture'};
ctx.validZip=await makeSyntheticZip(validBank,{'images/w1.png':samplePngBytes,'images/w1e.png':samplePngBytes});
ctx.badZip.name='damaged.zip';
await exec('run(()=>loadZips([badZip,validZip]))');
const batchStatus=get('#status').textContent;
const validImported=exec("banks().some(b=>b.id==='batch-valid')");
assert.deepEqual(
 [duplicateSummary.split('\n')[0],validImported,/damaged\.zip/.test(batchStatus)],
 ['추가 1 · 중복 1 · 충돌 0',true,true]
);
assert.match(batchStatus,/처리 실패/);
assert.deepEqual(exec("records.get(noteKey('multi-written','mw-1'))"),noteBefore);

// Exercise the deletion controller with a fresh store and real study sessions.
disk.clear();
exec("records.clear();selected=''");
ctx.bridge.remove = keys => {
 for (const key of keys) disk.delete(key);
};
exec('removeKeys=async keys=>{bridge.remove(keys);for(const key of keys)records.delete(key)}');
await load('app/sample.zip');
const targetBank = exec('banks()[0]');
const targetQuestionCount = exec('banks()[0].questions.filter(studyEligible).length');
ctx.newerBank = {...targetBank, version: targetBank.version + 1};
await exec("commit([[bankKey(newerBank),newerBank]])");
ctx.otherBank = {...writtenMulti, id:'delete-control', title:'삭제 대조 문제은행'};
ctx.otherZip = await makeSyntheticZip(ctx.otherBank, {
 'images/w1.png':samplePngBytes,
 'images/w1e.png':samplePngBytes
});
await exec('loadZip(otherZip)');
await click('학습 시작');
const otherSessionKey = exec('sessionKey(active())');
const otherBankKey = exec('bankKey(otherBank)');
exec('home()');
await click(targetBank.title + ' · ' + targetQuestionCount + '문항');
await click('학습 시작');
const targetSessionKey = exec('sessionKey(active())');
exec("scopeSel.roundKeys.clear();home()");

const deleteLabel = '선택 문제은행 삭제';
const inBankActions = () => tree().some(n => n.className === 'bank-actions' &&
 walk(n).some(child => child.tagName === 'BUTTON' && child.textContent === deleteLabel));
const memorySnapshot = () => structuredClone(Array.from(exec('records')));
const beforeDelete = memorySnapshot();
assert.equal(exec("all('b:').length"),3);
assert.equal(exec("all('s:').length"),2);
assert.equal(exec("records.get('active')"),targetSessionKey.slice(2));
assert.ok(inBankActions());

let acceptDelete = false;
let deletePrompts = 0;
ctx.confirm = () => { deletePrompts++; return acceptDelete; };
await click(deleteLabel);
assert.equal(deletePrompts,1);
assert.deepEqual(memorySnapshot(),beforeDelete);
assert.deepEqual([...disk],beforeDelete);
assert.equal(exec('selected'),targetBank.id);

acceptDelete = true;
await click(deleteLabel);
assert.equal(deletePrompts,2);
const expectedRemaining = beforeDelete.filter(([key]) => key === otherBankKey || key === otherSessionKey);
assert.ok(!exec("records.has('active') && current !== null"));
assert.deepEqual(memorySnapshot().filter(([key]) => key !== 'active'),expectedRemaining);
assert.deepEqual([...disk].filter(([key]) => key !== 'active'),expectedRemaining);
assert.equal(exec('selected'),ctx.otherBank.id);
assert.ok(exec('scopeSel.roundKeys.size')>0);
assert.ok(tree().some(n => n.tagName === 'BUTTON' && n.textContent === '학습 시작'));
assert.ok(inBankActions());

await click(deleteLabel);
assert.equal(deletePrompts,3);
assert.equal(exec("all('b:').length"),0);
assert.equal(exec("all('s:').length"),0);
assert.ok(![...disk.keys()].some(key => /^[bs]:/.test(key)));
assert.equal(exec('selected'),'');
assert.ok(tree().some(n => n.textContent === '교재에서 변환한 ZIP을 가져오거나 예제 3문항으로 시작하세요.'));
assert.ok(!inBankActions());
console.log('PASS bank deletion cancellation, version and session scoping, and empty state.');

// Bank discovery and study self-grading through their rendered controls.
ctx.choiceUiZip = await makeSyntheticZip({...writtenMulti, title:'Alpha Choice Bank'}, {
 'images/w1.png':samplePngBytes,
 'images/w1e.png':samplePngBytes
});
ctx.practicalUiZip = practicalZip;
await exec('loadZips([choiceUiZip,practicalUiZip])');
await load('app/sample.zip');
const hasClass = (node, name) => (node.className || '').split(/\s+/).includes(name);
const toolbar = () => tree().find(node => hasClass(node,'bank-toolbar'));
const listedBanks = () => {
 const list = tree().find(node => hasClass(node,'bank-list'));
 assert.ok(list);
 return walk(list).filter(node => node.tagName === 'BUTTON').map(node => node.textContent).sort();
};
const filterBanks = async label => {
 const bar = toolbar();
 assert.ok(bar);
 const control = walk(bar).find(node => node.tagName === 'BUTTON' && node.textContent === label);
 assert.ok(control,label);
 await control.click();
 await exec('queue');
};
const searchBanks = async query => {
 const search = walk(toolbar()).find(node => node.tagName === 'INPUT' && node.type === 'search');
 assert.ok(search);
 assert.match(search.placeholder,/문제은행 검색/);
 search.value = query;
 await search.oninput({target:search,currentTarget:search});
 await exec('queue');
};
const uiChoice = 'Alpha Choice Bank · 1문항';
const uiPractical = practicalMulti.title + ' · 1문항';
const uiSample = prior.title + ' · 3문항';
await filterBanks('전체');
assert.deepEqual(listedBanks(),[uiChoice,uiPractical,uiSample].sort());
const bankSection = tree().find(node => node.children.includes(toolbar()));
assert.ok(bankSection.children.indexOf(toolbar()) < bankSection.children.findIndex(node => hasClass(node,'bank-list')));
await filterBanks('실기');
assert.deepEqual(listedBanks(),[uiPractical,uiSample].sort());
await filterBanks('전체');
await searchBanks('aLpHa cHoIcE');
assert.deepEqual(listedBanks(),[uiChoice]);
await searchBanks('no matching bank');
assert.deepEqual(listedBanks(),[]);
await searchBanks('');
assert.deepEqual(listedBanks(),[uiChoice,uiPractical,uiSample].sort());

await click(uiPractical);
await click('학습 시작');
const gradeRow = () => tree().find(node => hasClass(node,'self-grade-row'));
assert.equal(gradeRow(),undefined);
await click('원문 답안 확인');
assert.ok(gradeRow());
assert.deepEqual(
 walk(gradeRow()).filter(node => node.tagName === 'BUTTON').map(node => node.textContent),
 ['자기 채점 · 정답','자기 채점 · 오답']
);
await click('자기 채점 · 정답');
assert.equal(exec("active().results['mp-1']"),'정답');
assert.ok(walk(gradeRow()).some(node => node.textContent === '자기 채점 · 정답' && hasClass(node,'selected')));
await click('자기 채점 · 오답');
assert.equal(exec("active().results['mp-1']"),'오답');
exec('home()');
await filterBanks('필기');
assert.deepEqual(listedBanks(),[uiChoice],'필기 should contain choice-only banks');
console.log('PASS bank type filters, title search, and practical study self-grade controls.');

// Grade using the sample bank's first choice question (answer: 2).
const scrollCalls = [];
ctx.scrollTo = (...args) => scrollCalls.push(args);
ctx.priorBankId = prior.id;
exec('selected=priorBankId;home()');
const instantCheckbox = () => {
 const control = tree().find(n => n.dataset.instant === '1');
 assert.ok(control, '즉시 채점 checkbox');
 assert.equal(control.type,'checkbox');
 return control;
};
const setInstant = async value => {
 const control = instantCheckbox();
 control.checked = value==='on';
 control.onchange();
 await exec('queue');
};
const explanationShown = () => tree().some(n => hasClass(n,'exp-box'));
const sampleResult = () => exec("active().results['demo-1']");
assert.equal(instantCheckbox().checked,false);
scrollCalls.length = 0;
await click('학습 시작');
assert.deepEqual(scrollCalls,[[0,0]]);
assert.equal(exec("active().ids[active().index]"),'demo-1');
await click('2번');
assert.equal(sampleResult(),undefined);
assert.equal(explanationShown(),false);
await click('정답 확인');
assert.equal(sampleResult(),'정답');
assert.equal(explanationShown(),true);
scrollCalls.length = 0;
await click('다음 →');
assert.equal(exec('active().index'),1);
assert.deepEqual(scrollCalls,[[0,0]]);

exec('home()');
await setInstant('on');
await click('학습 시작');
assert.equal(exec('active().instant'),true);
assert.equal(explanationShown(),false);
await click('2번');
assert.equal(sampleResult(),'정답');
assert.equal(explanationShown(),true);

exec('home()');
await setInstant('off');
await click('학습 시작');
const statusBeforeRapidClicks = get('#status').textContent;
const chooseFourth = click('4번');
const confirmAnswer = click('정답 확인');
await Promise.all([chooseFourth,confirmAnswer]);
assert.equal(get('#status').textContent,statusBeforeRapidClicks);
assert.equal(exec("active().answers['demo-1']"),4);
assert.equal(sampleResult(),'오답');
assert.equal(explanationShown(),true);
console.log('PASS manual and instant grading, study scroll resets, and queued answer confirmation.');

// Normalized years and rounds share a group across differently labeled ZIPs.
const cascadeBank = {
 ...structuredClone(writtenMulti),
 id: 'filter-cascade',
 title: 'Synthetic cascade bank',
 questions: [
  ['2025년','제2회 (2025-05-21)','회로이론'],
  ['2024','1회','전기기기'],
  ['2025','3회','전기자기학'],
  ['2024','1-2 combined','전력공학'],
  ['2025','2회','전력공학']
 ].map(([year,round,subject],index) => ({
  ...structuredClone(writtenMulti.questions[0]),
  certificate:'합성 자격증',
  id: `cascade-${index + 1}`,
  number: index + 1,
  year, round, subject
 }))
};
ctx.cascadeBank = cascadeBank;
const plainResult = source => JSON.parse(JSON.stringify(exec(source)));
assert.equal(exec("normalizeYear('２０２５년')"),'2025');
assert.deepEqual(plainResult("normalizeRound('제1회 (2025-02-07)')"),
 {key:'1회',label:'1회 (2025-02-07)',order:1,raw:'제1회 (2025-02-07)'});
assert.deepEqual(plainResult("normalizeRound('1-2 combined')"),
 {key:'1·2회 통합',label:'1·2회 통합',order:1.5,raw:'1-2 combined'});
assert.deepEqual(plainResult('classifyBank(cascadeBank)'), {cert:'합성 자격증',track:'필기'});
assert.deepEqual(plainResult(`buildTaxonomyTree(cascadeBank).years.map(year =>
 [year.year, year.rounds.map(round => [round.roundKey, round.total])])`),
 [['2025',[['2회',2],['3회',1]]],['2024',[['1회',1],['1·2회 통합',1]]]]);
assert.deepEqual(plainResult(`filterQuestionsBySelection(cascadeBank.questions,{
 years:new Set(['2025','2024']), rounds:['2회','1-2 combined'], subjects:['전력공학']
 }).questions.map(q => q.id)`),['cascade-4','cascade-5']);
assert.equal(exec("filterQuestionsBySelection(cascadeBank.questions,{year:'2025',round:'2회'}).isSingleFullSitting"),true);
assert.equal(exec("filterQuestionsBySelection(cascadeBank.questions,{year:'2025',round:'2회',subject:'전력공학'}).isSingleFullSitting"),false);
assert.equal(exec("filterQuestionsBySelection(cascadeBank.questions,{year:'1999'}).isSingleFullSitting"),false);

// Compare parsed ZIP content with different bank IDs, question IDs and round labels.
const fixtureImages = {'images/w1.png':samplePngBytes,'images/w1e.png':samplePngBytes};
ctx.unifiedZip = await makeSyntheticZip(cascadeBank,fixtureImages);
const singleSitting = {
 ...cascadeBank, id:'individual-sitting', title:'2025년 제2회',
 questions:[cascadeBank.questions[0],cascadeBank.questions[4]]
  .map((q,i) => ({...q,id:'individual-'+i,year:2025,round:'2회'}))
};
ctx.sittingZip = await makeSyntheticZip(singleSitting,fixtureImages);
ctx.unifiedBank = await exec('readBank(unifiedZip)');
ctx.sittingBank = await exec('readBank(sittingZip)');
assert.deepEqual(plainResult(`(({duplicateCount,totalCount,isFullyCovered,overlappingBanks}) =>
 [duplicateCount,totalCount,isFullyCovered,overlappingBanks.map(b => b.id)])
 (detectDuplicateQuestions([unifiedBank],sittingBank))`),[2,2,true,[cascadeBank.id]]);
assert.deepEqual(plainResult(`(({duplicateCount,totalCount,isFullyCovered}) =>
 [duplicateCount,totalCount,isFullyCovered])
 (detectDuplicateQuestions([sittingBank],unifiedBank))`),[2,5,false]);
console.log('PASS taxonomy normalization, scope filtering, and unified versus individual ZIP overlap.');

// Unknown answers are attempts, and a later correct result clears only the unknown flag.
exec("selected='multi-written';home()");
const note = () => exec("records.get(noteKey('multi-written','mw-1'))");
const latestResult = () => exec("active().results['mw-1']");
const answerUnknown = async () => {
 await click('모르는 문제');
 assert.equal(exec("active().answers['mw-1']"),'__unknown__');
};
await setInstant('on');
await click('학습 시작');
await toggleBookmark();
assert.equal(note().mark,true);
assert.equal(bookmarkControl().textContent,'★ 북마크');
await answerUnknown();
assert.equal(latestResult(),'오답');
assert.equal(note().flag,true);

exec('home()');
await setInstant('on');
await click('학습 시작');
await click('2번');
assert.equal(latestResult(),'정답');
assert.equal(Boolean(note().flag),false);
assert.equal(note().mark,true);

exec('home()');
await setInstant('on');
await click('학습 시작');
await answerUnknown();
assert.equal(latestResult(),'오답');
exec('home()');
await click('모의시험 시작');
await click('2번');
assert.equal(latestResult(),undefined);
assert.equal(note().flag,true);
await click('제출하기');
assert.equal(latestResult(),'정답');
assert.equal(Boolean(note().flag),false);
assert.equal(note().mark,true);
assert.ok(exec("buildHistoryIndex(all('s:'),'multi-written').get('mw-1').wrongCount") >= 2);

// Simulate a dangling active session left by a stale tab after the bank was removed.
assert.equal(exec('findOrphanedSessions(records).length'),0);
exec('records.delete(active().bank)');
assert.ok(exec('findOrphanedSessions(records).some(s => s.id === current)'));
assert.doesNotThrow(() => exec('show()'));
assert.ok(exec('homeShown'));
console.log('PASS persistent bookmark, unknown grading and clearing, retained wrong history, and orphan recovery.');

// A pending self-grade or blank submission is never a solved attempt.
const blanks = [{bankId:'X',results:{a:'미응답',b:'채점 제외',c:'오답'},updated:1},
                {bankId:'X',results:{c:'미응답'},updated:2}];
ctx.blanks=blanks;
assert.deepEqual(plainResult("Array.from(buildHistoryIndex(blanks,'X'),([id,v])=>[id,v.attempts,v.latest??null,v.latestSubmission])"),
 [['a',0,null,'미응답'],['b',0,null,'채점 제외'],['c',1,'오답','미응답']]);
assert.equal(exec("coversBank(unifiedBank,sittingBank)"),false,'matching labels alone are insufficient');
const sameProof=structuredClone(singleSitting);
sameProof.questions[0].id=cascadeBank.questions[0].id;
sameProof.questions[1].id=cascadeBank.questions[4].id;
ctx.sameProofZip=await makeSyntheticZip(sameProof,fixtureImages);
ctx.matching=await exec("readBank(sameProofZip)");
assert.equal(exec("coversBank(unifiedBank,matching)"),true);
for(const diff of [{rev:2},{subject:'다른 과목'},{answer:{...sameProof.questions[0].answer,ids:[3]}}]){
 ctx.changed=structuredClone(ctx.matching);
 Object.assign(ctx.changed.questions[0],diff);
 assert.equal(exec("coversBank(unifiedBank,changed)"),false);
}
ctx.markedSession={marked:{'mw-1':true}};
exec("records.set(noteKey('multi-written','mw-1'),{mark:false})");
assert.equal(exec("isBookmarked('multi-written','mw-1',markedSession)"),false);
const brokenRows=[
 [['s:missing',{id:'missing',bank:'b:missing',bankId:'missing'}]],
 [['n:missing',{mark:true}]],
 [['n:["a","b"]',{mark:'false'}]],
 [['n:["a","b"]',{mark:true}],['n:["a","b"]',{mark:false}]],
 [['active','bad']],
 [{key:'bad'}]
];
for (const rows of brokenRows) {
 const payload=JSON.stringify(rows);
 ctx.pack=new Blob([JSON.stringify({format:1,payload,sha256:await exec('textDigest('+JSON.stringify(payload)+')')})]);
 const size=disk.size;
 await assert.rejects(exec("restore(pack)"));
 assert.equal(disk.size,size);
}
console.log('PASS scored progress, latest submission, ambiguous history isolation, cleared bookmark, invalid restore rollback.');

// Scheduling follows local calendar days and never changes historical scores.
const nowDay=exec("studyDay()");
const schedule=(rows,note={},pace='normal')=>{
 ctx.scheduleHistory={graded:rows.map(([result,confidence,age])=>({result,confidence,time:Date.now()-86400000*age})),wrongCount:rows.filter(r=>r[0]==='오답').length};
 ctx.scheduleNote=note;ctx.pace=pace;
 return plainResult("reviewSchedule(scheduleHistory,scheduleNote,studyDay(),pace)");
};
assert.equal(schedule([]).unseen,true);
assert.equal(schedule([['오답',null,0]]).ready,false);
assert.equal(schedule([['오답',null,1]]).ready,true);
assert.equal(schedule([['오답',null,0]],{flag:true}).ready,true);
assert.equal(schedule([['정답','unsure',0]]).due,nowDay+1);
assert.equal(schedule([['정답','guess',0]]).due,nowDay+1);
for (const [count,days] of [[1,3],[2,7],[3,14],[4,30],[6,30]]) {
 const sequence=Array.from({length:count},(_,n)=>['정답','sure',n]);
 assert.equal(schedule(sequence).due,nowDay+days);
}
assert.equal(schedule([['정답','sure',0]],{},'short').due,nowDay+1);
assert.equal(schedule([['정답','sure',0],['오답',null,1],['정답','sure',2]]).due,nowDay+3);
console.log('PASS local calendar review intervals, low confidence, unknown, streak breaks, and short pace.');

await exec('loadZip(unifiedZip)');
await click('선택 해제');
function pickScope(field,value){
 const input=tree().find(n=>n.dataset?.[field]===value);
 assert.ok(input,value);
 input.checked=true;
 input.onchange();
}
pickScope('taxSubject','전력공학');
assert.equal(exec('scopeSel.roundKeys.size'),4);
assert.equal(exec('scopeSel.subjects.size'),1);
assert.equal(tree().find(n=>n.dataset?.scopeSummary).textContent,'선택: 2문항 / 전체 5문항');
await click('선택 해제');
pickScope('taxRound',tree().find(n=>n.dataset?.taxRound).dataset.taxRound);
assert.equal(exec('scopeSel.subjects.size'),4);
exec('scopeSel.subjects.clear();home()');
pickScope('taxSubject','전력공학');
assert.equal(exec('scopeSel.roundKeys.size'),1);
console.log('PASS subject and round reselection after clearing filters.');
