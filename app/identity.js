'use strict';

// IDs written into old sessions are immutable. This is a view over their evidence.
const noteKey = (bid,qid) => 'n:' + JSON.stringify([bid,qid]);
const questionIndexes = new WeakMap();
const verifiedDirect = new WeakSet();
const directEdition = new Map([
 // The first direct sitting predates provenance. Its compressed and full-resolution
 // images differ. Only these two complete, checked format-1 manifests may bridge it.
 ['fire-electric-20250207-direct-full', 'e630072e0abcfed7ed09cffa77428f1dbc77f9c53c22332befb2e4ac577633d4'],
 ['7f75a9bb-36cd-5a62-a0b0-e8065244d614', 'bd8775f19bd069b9a788597056ebbe33072ac9b56fef864bd97192532b6a9f61']
]);

function manifestOf(bank) {
 const {images, ...metadata} = bank;
 return metadata;
}

async function verifyEdition(bank) {
 const expected = directEdition.get(bank.id);
 if (!expected || verifiedDirect.has(bank)) return;
 const meta = new TextEncoder().encode(JSON.stringify(manifestOf(bank)));
 if (await digest(meta) === expected) {
  verifiedDirect.add(bank);
  questionIndexes.delete(bank);
 }
}

function questionEvidence(bank, q, classification) {
 const key = questionCanonicalKey(bank, q, classification);
 const native = q.permanentId || q.id.replace(/^\d{4}-round(?:[1-9]|\d-\d-combined)-80-/, '');
 if (!studyEligible(q) || !normalizeRound(q.round).key || !/^\d{4}$/.test(normalizeYear(q.year)) ||
     !subjectFor(q) || !taxonomyText(q.number) || !native) return null;
 const areas = q.provenance?.areas;
 let proof;
 if (verifiedDirect.has(bank) && /^fe-20250207-\d{3}$/.test(native)) {
  proof = ['direct-20250207',q.page,q.sourcePages,q.explanationPages];
 } else if (Array.isArray(areas) && areas.length === q.images.length+q.explanations.length &&
    areas.every(a=>/^[a-f0-9]{64}$/.test(a.sourceSha256) && Array.isArray(a.pixelBox) && a.pixelBox.length===4)) {
  proof = areas.map(a=>[a.kind,a.sourceSha256,a.pixelBox]);
 } else {
  proof = [...q.images,...q.explanations].map(name=>bank.hashes[name]);
  if (!proof.length || !proof.every(x=>/^[a-f0-9]{64}$/.test(x))) return null;
 }
 return JSON.stringify([key,native,q.rev,q.type,q.options,q.answer.kind,[...q.answer.ids].sort(),proof]);
}

function questionIndex(bank) {
 if (questionIndexes.has(bank)) return questionIndexes.get(bank);
 const byId = new Map(), byEvidence = new Map(), evidence = new Map();
 const classification = classifyBank(bank);
 for (const q of bank.questions) {
  byId.set(q.id,q);
  const value = questionEvidence(bank,q,classification);
  if (!value) continue;
  if (byEvidence.has(value)) {
   evidence.delete(byEvidence.get(value));
   byEvidence.set(value,null); // no association for an ambiguous pair
  } else {
   byEvidence.set(value,q.id);
   evidence.set(q.id,value);
  }
 }
 const entry = {byId,byEvidence,evidence};
 questionIndexes.set(bank,entry);
 return entry;
}

function coversBank(larger, smaller) {
 if (larger.id === smaller.id || !smaller.questions.length || larger.questions.length < smaller.questions.length) return false;
 const index = questionIndex(smaller);
 const known = questionIndex(larger).byEvidence;
 return index.evidence.size === smaller.questions.length &&
  [...index.evidence.values()].every(value=>known.get(value));
}

function catalogue(snapshot) {
 const latest = new Map();
 for (const [key,bank] of snapshot) if (key.startsWith('b:')) {
  if (!latest.has(bank.id) || latest.get(bank.id).version < bank.version) latest.set(bank.id,bank);
 }
 const visible = [], covered = [];
 const ordered = [...latest.values()].sort((a,b)=>b.questions.length-a.questions.length);
 for (const bank of ordered) {
  const parent = visible.find(other=>coversBank(other,bank));
  if (parent) covered.push({bank,parent});
  else visible.push(bank);
 }
 return {visible:[...latest.values()].filter(b=>visible.includes(b)),covered,latest};
}

// This cache only retains a single library. A replacement snapshot invalidates it.
let aliasCache = null;
function aliases() {
 if (aliasCache?.snapshot === records && aliasCache.size===records.size) return aliasCache.keys;
 const list = all('b:');
 const groups = new Map(), keys = new Map();
 for (const b of catalogue(records).latest.values()) {
  for (const [id,proof] of questionIndex(b).evidence) {
   if (!groups.has(proof)) groups.set(proof,[]);
   groups.get(proof).push(noteKey(b.id,id));
  }
 }
 for (const group of groups.values()) {
  if (group.length>1) for (const key of group) keys.set(key,group);
 }
 aliasCache = {snapshot:records,size:records.size,keys};
 return keys;
}

function noteKeys(bid,qid) {
 const key = noteKey(bid,qid);
 return aliases().get(key) || [key];
}

function linkedNote(bid,qid) {
 const entries = noteKeys(bid,qid).map(k=>records.get(k)).filter(Boolean);
 // Old note rows have no timestamp. Positive flags win ties until explicitly cleared.
 if (entries.length<=1) return entries[0] || {};
 const ordered = entries.sort((a,b)=>(a.updated||0)-(b.updated||0));
 const note = Object.assign({},...ordered);
 for (const field of ['mark','flag']) {
  const explicit = ordered.filter(v=>Object.hasOwn(v,field));
  if (explicit.length) note[field] = explicit.some(v=>v[field] && (v.updated||0)===(explicit.at(-1).updated||0));
 }
 return note;
}

function noteChanges(bid,qid,patch) {
 const updated = Date.now();
 return noteKeys(bid,qid).map(key=>[key,{...records.get(key),...patch,updated}]);
}

function isBookmarked(bid,qid,session) {
 return Boolean(linkedNote(bid,qid).mark ?? session?.marked?.[qid]);
}

async function toggleBookmark(bid,qid) {
 const session = active();
 const next = !isBookmarked(bid,qid,session);
 const changes = noteChanges(bid,qid,{mark:next});
 if (session) {
  const updated = editSession(session);
  updated.marked[qid]=next;
  updated.updated=Date.now();
  changes.push([sessionKey(updated),updated]);
 }
 await commit(changes);
 show();
}

function historyFor(bank,onlyId=null) {
 const target = questionIndex(bank), exact=bankKey(bank);
 const sessions=all('s:');
 if (onlyId) {
  const evidence=target.evidence.get(onlyId);
  return buildHistoryIndex(sessions,bank.id,(session,id)=>onlyId,(session)=>{
   const source=records.get(session.bank);
   if (!source) return null;
   if (session.bank===exact) return onlyId;
   if (evidence) return questionIndex(source).byEvidence.get(evidence);
   const before=questionIndex(source).byId.get(onlyId), after=target.byId.get(onlyId);
   return source.id===bank.id && before && after && before.rev===after.rev && same(before.answer,after.answer)?onlyId:null;
  });
 }
 return buildHistoryIndex(sessions,bank.id,(session,id)=>{
  const original = records.get(session.bank);
  if (!original) return null;
  if (exact === session.bank) return id;
  const proof = questionIndex(original).evidence.get(id);
  const linked = proof && target.byEvidence.get(proof);
  if (linked) return linked;
  // A non-dated, locally edited sample can retain its history at the same revision.
  const before = questionIndex(original).byId.get(id), after = target.byId.get(id);
  return !proof && bank.id===original.id && before && after && before.rev===after.rev &&
   same(before.answer,after.answer) ? id : null;
 });
}
