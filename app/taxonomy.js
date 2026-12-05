'use strict';

function taxonomyText(value) {
 return String(value ?? '').normalize('NFKC').trim().replace(/\s+/g, ' ');
}

function normalizeYear(value) {
 return taxonomyText(value).replace(/^(\d{4})\s*년$/, '$1');
}

function normalizeRound(raw) {
 const text = taxonomyText(raw);
 const combined = text.match(/^(?:제\s*)?(\d+)\s*(?:회\s*)?[·・&,/~–—-]\s*(?:제\s*)?(\d+)\s*(?:회\s*)?(?:통합|combined)?$/i);
 if (combined) {
  const [first, second] = combined.slice(1).map(Number).sort((a, b) => a - b);
  const key = first + '·' + second + '회 통합';
  return {key, label:key, order:(first + second) / 2, raw};
 }
 const single = text.match(/^(?:제\s*)?(\d+)\s*(?:회)?(?:\s*\(([^)]+)\))?$/);
 if (single) {
  const order = Number(single[1]);
  const key = order + '회';
  return {key, label:single[2] ? key + ' (' + single[2].trim() + ')' : key, order, raw};
 }
 return {key:text, label:text || '회차 미상', order:Infinity, raw};
}

function classifyBank(bank) {
 const questions = bank.questions || [];
 const title = taxonomyText(bank.title);
 const cert = taxonomyText(bank.certificate) ||
  questions.map(q => taxonomyText(q.certificate)).find(Boolean) || title || taxonomyText(bank.id);
 const explicit = taxonomyText(bank.track);
 const practical = /실기/.test(title) || (questions.length > 0 && questions.every(q => q.subject === '실기' || ['written', 'calculation'].includes(q.type) || q.answer?.kind === 'self'));
 return {cert, track:explicit === '필기' || explicit === '실기' ? explicit : practical ? '실기' : '필기'};
}

function questionCanonicalKey(bank, q, classification = classifyBank(bank)) {
 const {cert, track} = classification;
 const year = normalizeYear(q.year);
 const round = normalizeRound(q.round).key;
 const number = taxonomyText(q.number);
 if (!/^\d{4}$/.test(year) || !round || !number) return JSON.stringify([bank.id, q.id]);
 return JSON.stringify([taxonomyText(q.certificate) || cert, track, year, round, taxonomyText(q.subject), number]);
}

function detectDuplicateQuestions(existingBanks, candidateBank) {
 const candidateClass = classifyBank(candidateBank);
 const candidateKeys = (candidateBank.questions || []).map(q => questionCanonicalKey(candidateBank, q, candidateClass));
 const wanted = new Set(candidateKeys);
 const covered = new Set();
 const overlappingBanks = [];
 for (const bank of existingBanks) {
  const classification = classifyBank(bank);
  let overlaps = false;
  for (const q of bank.questions || []) {
   const key = questionCanonicalKey(bank, q, classification);
   if (wanted.has(key)) {
    covered.add(key);
    overlaps = true;
   }
  }
  if (overlaps) overlappingBanks.push(bank);
 }
 const duplicateCount = candidateKeys.filter(key => covered.has(key)).length;
 const totalCount = candidateKeys.length;
 return {duplicateCount, totalCount, isFullyCovered:totalCount > 0 && duplicateCount === totalCount, overlappingBanks};
}

function buildHistoryIndex(sessions, bankId) {
 const entries = new Map();
 for (const session of sessions) {
  if (session.bankId !== bankId) continue;
  for (const [qid, result] of Object.entries(session.results || {})) {
   if (!result) continue;
   if (!entries.has(qid)) entries.set(qid, []);
   entries.get(qid).push({result, time:session.resultTimes?.[qid] ?? session.updated ?? 0});
  }
 }
 const history = new Map();
 for (const [qid, attempts] of entries) {
  const results = attempts.sort((a, b) => b.time - a.time).map(entry => entry.result);
  history.set(qid, {latest:results[0], results, attempts:results.length, wrongCount:results.filter(result => result === '오답').length});
 }
 return history;
}

function buildTaxonomyTree(bank, questions = bank.questions, historyIndex = new Map()) {
 const years = new Map();
 const subjects = new Map();
 const tree = {...classifyBank(bank), total:0, solved:0, correct:0, wrong:0};
 const count = (group, q, solved) => {
  group.total++;
  group.solved += Number(solved);
  group.ids?.push(q.id);
 };
 const groupFor = (groups, key, fields) => {
  if (!groups.has(key)) groups.set(key, {...fields, total:0, solved:0, ids:[]});
  return groups.get(key);
 };
 for (const q of questions) {
  const latest = historyIndex.get(q.id)?.latest;
  const solved = Boolean(latest);
  const year = normalizeYear(q.year);
  const {key:roundKey, label, order} = normalizeRound(q.round);
  const subject = taxonomyText(q.subject);
  const yearGroup = groupFor(years, year, {year, rounds:new Map()});
  const roundGroup = groupFor(yearGroup.rounds, roundKey, {roundKey, label, order, subjects:new Map()});
  if (label.length > roundGroup.label.length) roundGroup.label = label;
  count(tree, q, solved);
  tree.correct += Number(latest === '정답');
  tree.wrong += Number(latest === '오답');
  count(yearGroup, q, solved);
  count(roundGroup, q, solved);
  count(groupFor(roundGroup.subjects, subject, {subject}), q, solved);
  count(groupFor(subjects, subject, {subject}), q, solved);
 }
 tree.years = [...years.values()].sort((a, b) => b.year.localeCompare(a.year)).map(year => ({
  ...year,
  rounds:[...year.rounds.values()].sort((a, b) => a.order - b.order || a.label.localeCompare(b.label)).map(round => ({
   ...round, subjects:[...round.subjects.values()]
  }))
 }));
 tree.subjects = [...subjects.values()];
 return tree;
}

function filterQuestionsBySelection(questions, selection = {}) {
 const selected = (plural, singular, normalize) => {
  const value = selection[plural] ?? selection[singular];
  const values = typeof value === 'string' || typeof value === 'number' ? [value] : value || [];
  return new Set([...values].map(normalize).filter(Boolean));
 };
 const hasRoundKeys = selection.roundKeys !== undefined && selection.roundKeys !== null;
 const roundKeys = hasRoundKeys ? new Set([...selection.roundKeys]) : null;
 const hasExplicitSubjects = selection.subjects !== undefined && selection.subjects !== null && !selection.subject;
 const years = selected('years', 'year', normalizeYear);
 const rounds = selected('rounds', 'round', value => normalizeRound(value).key);
 const subjects = selected('subjects', 'subject', taxonomyText);
 const filtered = questions.filter(q => {
  const y = normalizeYear(q.year);
  const rk = normalizeRound(q.round).key;
  const sub = taxonomyText(q.subject);
  if (hasRoundKeys && !roundKeys.has(y + '::' + rk)) return false;
  if (years.size && !years.has(y)) return false;
  if (rounds.size && !rounds.has(rk)) return false;
  if (hasExplicitSubjects && subjects.size === 0) return false;
  if (subjects.size && !subjects.has(sub)) return false;
  return true;
 });
 const year = normalizeYear(filtered[0]?.year);
 const round = normalizeRound(filtered[0]?.round);
 const sameSitting = q => normalizeYear(q.year) === year && normalizeRound(q.round).key === round.key;
 const isSingleFullSitting = Boolean(year && round.key && filtered.every(sameSitting) &&
  questions.filter(sameSitting).length === filtered.length);
 return {questions:filtered, isSingleFullSitting, sittingLabel:isSingleFullSitting ? year + '년 ' + round.label : ''};
}

function findOrphanedSessions(recordsMap) {
 return [...recordsMap].filter(([key, session]) =>
  key.startsWith('s:') && session && !recordsMap.get(session.bank)).map(([, session]) => session);
}
