/* Offline harness for the Admin > Duplicates pane (app/templates/index.html; December 7, 2026): the page's
   own functions, taken from its source and run headless. What a group may be ticked with (admDupCheck), what
   is sent to merge (admDupSpecs), whose values stand (admDupValuesFrom), the lines a card and a near miss
   read (admDupOutcome, admDupStat, admNearHeadline, admNearVerdict), and how numbers, dates and run dates
   read. Then small breaks of them that these checks must catch.

   Run:  node scripts/helpers/test_page_duplicates.js */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const PAGE = fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'templates', 'index.html'), 'utf8');
const RECORD = fs.readFileSync(path.join(__dirname, 'record.py'), 'utf8');

let pass = 0, fail = 0, quiet = false, failed = false;
function eq(label, got, want) {
  const g = JSON.stringify(got), w = JSON.stringify(want);
  if (g === w) { if (!quiet) pass++; return; }
  failed = true;
  if (!quiet) { fail++; console.log('  FAIL ' + label + '\n       got:  ' + g + '\n       want: ' + w); }
}

function fnSrc(page, name) {
  const i = page.indexOf(`\nfunction ${name}(`);
  if (i < 0) throw new Error('no function ' + name);
  let depth = 0, j = page.indexOf('{', i);
  for (; j < page.length; j++) {
    if (page[j] === '{') depth++;
    else if (page[j] === '}' && --depth === 0) break;
  }
  return page.slice(i + 1, j + 1);
}
function constSrc(page, name) {
  const i = page.indexOf(`\nconst ${name} =`);
  if (i < 0) throw new Error('no const ' + name);
  return page.slice(i + 1, page.indexOf(';\n', i) + 1);
}

const CONSTS = ['ADM_MONTHS', 'admRatio', 'ADM_ANALYSES', 'admAnalysis', 'ADM_SHORT', 'admInputShort',
                'admInputCap', 'ADM_ORDER', 'admByOrder', 'admAnd', 'admPairKey', 'admStamp', 'admNewest',
                'admPlural',
                'FORBIDDEN_NAME_CHARS'];
const FNS = ['admDay', 'admWhen', 'admNum', 'admRunDate', 'admDupGroups', 'admDupNear', 'admDupDurability',
             'admDupName',
             'admNewNameProblem', 'admDupCheck', 'admDupSpecs', 'admDupValuesFrom', 'admDupInputsOf',
             'admDupOutcome', 'admDupStat', 'admNearHeadline', 'admNearVerdict', 'sampleNameError',
             'escapeHtml', 'escapeAttr'];

function load(page) {
  const src = CONSTS.map(n => constSrc(page, n)).join('\n') + '\n'
    + FNS.map(n => fnSrc(page, n)).join('\n') + '\n'
    + `var ADM_STATE = {}, ADM_SAMPLES = [];
       function scriptDisplayName(s) { return s; }
       this.out = { set: (st, samples) => { ADM_STATE = st; ADM_SAMPLES = samples || []; },
         ${FNS.filter(n => n.startsWith('adm')).join(', ')}, admAnd, admRatio, admNewest };`;
  const ctx = {};
  vm.runInNewContext(src, ctx);
  return ctx.out;
}

/* a scan: two groups and a near miss, as the server sends them */
const mem = (key, name, ts, units, extra) => Object.assign({
  key, sample_name: name, run_date: '2026-11-25', stand: 'FCTS 2', timestamp: ts, script: 'S',
  units: units.length, unit_keys: units, n_jobs: 1, bin_id: key, date_ok: true, files: 24 }, extra || {});
const U15 = [['polcurve', 'b5'], ['polcurve', 'c5'], ['eis', 'b5'], ['ecsa', 'b5'], ['ecsa', 'c5'], ['ecsa', 'd5']];
function scan() {
  return {
    groups: [
      { group: 1, members: [mem('A1', '261118_PX4-C2-BOL', '2026-11-19T14:02:00Z', U15.slice(0, 3)),
                            mem('A2', '261118_PX4-C2-BOL-redo', '2026-11-21T09:40:00Z', U15.slice(0, 3))],
        pairs: [{ pair: ['A1', 'A2'], agreed: 15, differed: 0, units_differing: [], inputs_changed: [], explained: null }],
        evidence_kinds: ['identical measurements'], marked_pairs: [] },
      { group: 2, members: [mem('G1', '261120_GDL_LowLoad', '2026-11-20T16:15:00Z', U15.slice(3)),
                            mem('G2', '261120_GDL-LowLoad', '2026-11-22T11:02:00Z', U15),
                            mem('G3', '2611120_GDL-LowLoad', '2026-11-22T11:40:00Z', U15.concat([['ocv', 'a1']]),
                                { date_ok: false })],
        pairs: [], evidence_kinds: ['name spelled two ways'], marked_pairs: [['G1', 'G3']] },
    ],
    near_misses: [{ pair: ['N1', 'N2'], names: ['261125_AB7', '261125_AB7-fix'], class: 'files',
                    headline: { kind: 'input', label: 'Cathode Pt loading', unit: 'mg/cm²', a: 0.4, b: 0.2, more: 0 },
                    agreed: 81, differed: 9 }],
    marks: [],
  };
}
const fresh = (keys) => ({ tick: false, include: new Set(keys), name: null, newName: '', prefer: null });
function state() {
  const st = { scan: scan(), sub: 'dups', g: {}, added: [], flash: '' };
  st.scan.groups.forEach(g => { st.g['g' + g.group] = fresh(g.members.map(m => m.key)); });
  return st;
}
/* the AB7 pair added from near misses: the loading halved, its ECSA units differing */
function addAb7(st, prefer) {
  st.added.push({ gid: 'n1', nearKey: 'N1|N2', added: true, marked: [], kinds: ['added from near misses'],
    members: [mem('N1', '261125_AB7', '2026-11-25T10:12:00Z', U15), mem('N2', '261125_AB7-fix', '2026-11-25T15:47:00Z', U15)],
    pairs: [{ pair: ['N1', 'N2'], agreed: 81, differed: 9, units_differing: [['ecsa', 'b5'], ['ecsa', 'c5'], ['ecsa', 'd5']],
              inputs_changed: [{ input: 'loading', label: 'Cathode Pt loading', unit: 'mg/cm²', a: 0.4, b: 0.2, same: false }],
              explained: { input: 'loading', label: 'Cathode Pt loading', count: 9, ratios: [2] } }] });
  st.g.n1 = Object.assign(fresh(['N1', 'N2']), { tick: true, name: '261125_AB7', prefer: prefer || null });
}
const SAMPLES = [{ key: 'A1', sample_name: '261118_PX4-C2-BOL' }, { key: 'A2', sample_name: '261118_PX4-C2-BOL-redo' },
                 { key: 'X9', sample_name: '261201_Other' }];

function checks(page) {
  let P;
  try { P = load(page); } catch (e) { eq('the pane\'s functions load: ' + e.message, false, true); return; }

  /* numbers, dates and run dates */
  eq('numbers read with their places', [0.4, 0.2, 25, 30.71, 0.9312, 61.4200000001, [0.4, 0.2], null, 'x'].map(P.admNum),
     ['0.40', '0.20', '25.0', '30.71', '0.9312', '61.42', '0.40 / 0.20', '—', 'x']);
  eq('a ratio to three places', P.admRatio(2.0000001), '×2.000');
  eq('a day and an analysis time', [P.admDay('2026-11-18'), P.admWhen('2026-11-19T14:02:00Z'), P.admDay('')],
     ['18 Nov 2026', '19 Nov 14:02', '']);
  const py = (/^_RUN_DATE_RE = re\.compile\(r'([^']*)'\)$/m.exec(RECORD) || [])[1];
  eq('the page reads a run date as record.parse_run_date does', page.includes(`String(name || '').match(/${py}/)`), true);
  eq('run dates from names', ['261118_PX4', '261118-A', '261118', '2611120_GDL', '261131_X', '261118x', ''].map(P.admRunDate),
     ['2026-11-18', '2026-11-18', '2026-11-18', '', '', '', '']);
  eq('lists read as a sentence', [P.admAnd(['c5', 'd5']), P.admAnd(['b5', 'c5', 'd5']), P.admAnd(['x'])],
     ['c5 and d5', 'b5, c5 and d5', 'x']);

  /* what a group may be ticked with */
  let st = state();
  P.set({ dup: st }, SAMPLES);
  const gs = () => P.admDupGroups();
  const chk = i => P.admDupCheck(gs()[i]);
  eq('two groups, numbered', gs().map(g => [g.gid, g.n]), [['g1', 1], ['g2', 2]]);
  eq('no name, no tick', chk(0), { ok: false, msg: 'Choose the name this sample keeps, then tick the group.' });
  st.g.g1.name = '261118_PX4-C2-BOL';
  eq('a member\'s name chosen: it may be ticked', chk(0).ok, true);
  st.g.g1.include.delete('A2');
  eq('one entry is not a merge', String(chk(0).msg).startsWith('Tick at least two entries to merge.'), true);
  st.g.g1.include.add('A2');
  st.g.g2.include.delete('G1');
  eq('an entry left out is counted and named', chk(1).msg,
     'Choose the name this sample keeps, then tick the group. 2 of 3 entries would merge; 261120_GDL_LowLoad is left out.');
  st.g.g2.name = '261120_GDL_LowLoad';
  eq('a name belonging to an entry left out is refused', String(chk(1).msg).startsWith('That name belongs to an entry left out'), true);
  st.g.g2.include.add('G1');
  st.g.g2.name = '261120_GDL-LowLoad';
  eq('a pair marked not duplicates cannot merge', chk(1).msg,
     '261120_GDL_LowLoad and 2611120_GDL-LowLoad were marked not duplicates: leave one of them out.');
  st.g.g2.include.delete('G3');
  eq('with one of them left out, it can', chk(1).ok, true);
  st.g.g2.name = '__new__';
  st.g.g2.newName = '261201_Other';
  eq('a new name another sample has is refused', String(chk(1).msg).startsWith('261201_Other is already used by another stored sample'), true);
  st.g.g2.newName = '261120_GDL:1';
  eq('a new name Windows refuses', String(chk(1).msg).startsWith('Sample name cannot contain :'), true);
  st.g.g2.newName = '   ';
  eq('a new name typed blank', chk(1).msg, 'Type the new name, or choose one of the group\'s.');
  st.g.g1.name = '__new__';
  st.g.g1.newName = '261118_PX4-C2-BOL-redo';
  eq('a new name one of the group\'s own entries has is no clash', chk(0).ok, true);
  st.g.g1.newName = '261118_PX4-New';
  st.g.g2.newName = '261118_PX4-New';
  st.g.g1.tick = true;
  eq('two groups under one name: the second is refused', String(chk(1).msg).startsWith('Group 1 keeps that name too'), true);
  st.g.g1.newName = '261118_PX4-C2-BOL-redo';
  st.g.g2.newName = '261120_GDL-LowLoad-A';
  eq('a fresh new name is taken', chk(1).ok, true);

  /* what is sent */
  st.g.g2.tick = true;
  eq('what merge-groups is sent: the ticked groups, the entries in, the name, new or not',
     P.admDupSpecs(), [{ keys: ['A1', 'A2'], keep_name: '261118_PX4-C2-BOL-redo', new_name: true },
                      { keys: ['G1', 'G2'], keep_name: '261120_GDL-LowLoad-A', new_name: true }]);
  st.g.g2.prefer = 'G3';
  eq('a preference for an entry left out is not sent', 'prefer' in P.admDupSpecs()[1], false);
  st.g.g2.prefer = 'G1';
  eq('one for an entry in is', P.admDupSpecs()[1].prefer, 'G1');
  st.g.g1.tick = false;
  eq('an unticked group is not sent', P.admDupSpecs().map(s => s.keys[0]), ['G1']);

  /* whose values stand, and the lines a card reads */
  st = state();
  addAb7(st);
  P.set({ dup: st }, SAMPLES);
  const ab = gs()[2];
  eq('the added pair is group 3', [ab.gid, ab.n], ['n1', 3]);
  eq('the newest\'s values by default', P.admDupValuesFrom(ab), 'N2');
  const out = P.admDupOutcome(ab, P.admDupCheck(ab));
  eq('the outcome: entries, name, units, whose values and why, the bins',
     out, '<div class="adm-grp-out"><span class="adm-arrow">→</span> 2 entries become 1 sample named <b>261125_AB7</b> · '
     + '6 units · 261125_AB7-fix&#39;s values stand: its 3 ECSA units (Pt loading 0.20) replace 261125_AB7&#39;s, and the '
     + 'other 3 units agree exactly · stored in the newest entry&#39;s bin; the other bin is left in place, unlisted</div>');
  st.g.n1.prefer = 'N1';
  eq('the older\'s when chosen', P.admDupOutcome(ab, P.admDupCheck(ab)).includes(
     '261125_AB7&#39;s values stand: its 3 ECSA units (Pt loading 0.40) replace 261125_AB7-fix&#39;s'), true);
  eq('a card\'s count: what differs, and what explains it', P.admDupStat(ab), '9 of 90 fields differ, all from the Pt loading');
  eq('the members\' settings, as they differ', P.admDupInputsOf(ab, 'N1'), 'Pt loading 0.40 mg/cm²');
  ab.pairs[0].explained.count = 4;
  eq('a setting explaining some of what differs is not said to explain it all', P.admDupStat(ab), '9 of 90 fields differ');
  ab.pairs[0].explained.count = 9;
  st.g.g2.include.delete('G3');
  st.g.g2.name = '261120_GDL-LowLoad';
  const g2 = gs()[1];
  eq('units are counted over the entries merging only',
     P.admDupOutcome(g2, P.admDupCheck(g2)).includes(' · 6 units · '), true);
  st.g.g1.name = '261118_PX4-C2-BOL';
  const g1 = gs()[0];
  eq('agreeing exactly', [P.admDupStat(g1), P.admDupOutcome(g1, P.admDupCheck(g1)).includes(' · 3 units · the values agree exactly · ')],
     ['15 fields agree exactly', true]);
  st.g.g1.name = '__new__';
  st.g.g1.newName = 'PX4-C2';
  eq('a name with no date says the sample will have none',
     P.admDupOutcome(g1, P.admDupCheck(g1)).includes('it has no run date: the name does not start with one'), true);
  st.g.g1.name = '261118_PX4-C2-BOL';
  st.g.n1.prefer = 'N1';
  eq('values from the older: the outcome names its bin as the one kept',
     P.admDupOutcome(ab, P.admDupCheck(ab)).includes('stored in 261125_AB7&#39;s bin, whose values stand; the other bin is'),
     true);
  st.g.n1.prefer = null;
  eq('by default the newest entry\'s bin', P.admDupOutcome(ab, P.admDupCheck(ab)).includes('stored in the newest entry&#39;s bin'),
     true);
  eq('a tie on time goes to the larger key, as on the server',
     [P.admNewest([mem('K1', 'y', 't', []), mem('K2', 'x', 't', [])]).key,
      P.admNewest([mem('K2', 'x', 't', []), mem('K1', 'y', 't', [])]).key], ['K2', 'K2']);
  // An entry in two ticked groups.
  st.added.push({ gid: 'n2', nearKey: 'A1|N9', added: true, marked: [], kinds: ['added from near misses'],
    members: [mem('A1', '261118_PX4-C2-BOL', '2026-11-19T14:02:00Z', U15), mem('N9', '261118_PX4-other', '2026-11-30T10:00:00Z', U15),
              mem('N8', '261118_PX4-other2', '2026-11-30T11:00:00Z', U15)],
    pairs: [] });
  st.g.n2 = Object.assign(fresh(['A1', 'N9', 'N8']), { name: '261118_PX4-other' });
  st.g.g1.tick = true;
  eq('an entry already in a ticked group cannot merge in another', String(P.admDupCheck(gs()[3]).msg),
     '261118_PX4-C2-BOL is also in group 1: an entry merges into one sample only. Leave it out of one of them.');
  st.g.n2.include.delete('A1');
  eq('... and can once it is left out of one', P.admDupCheck(gs()[3]).ok, true);
  st.added.pop();
  delete st.g.n2;
  // FC Durability: the newest run stands whole.
  ab.members.forEach(m => { m.durability = true; });
  st.g.n1.prefer = 'N1';
  eq('a durability group sends no values choice, and its values are the newest\'s',
     [P.admDupSpecs().find(x => x.keys.includes('N1')).prefer, P.admDupValuesFrom(ab)], [undefined, 'N2']);
  eq('its outcome does not count units it cannot know',
     P.admDupOutcome(ab, P.admDupCheck(ab)).includes('its FC Durability measurements are the newest run&#39;s, and the '
                                                     + 'review lists any it drops'), true);
  ab.members.forEach(m => { delete m.durability; });
  st.g.n1.prefer = null;
  eq('the near misses not added', P.admDupNear().length, 0);
  st.added = [];
  eq('... and back when the pair is returned', P.admDupNear().length, 1);

  /* a near miss */
  const nm = st.scan.near_misses[0];
  eq('a headline naming the setting', P.admNearHeadline(nm),
     '<span class="hl warn">Cathode Pt loading 0.40 → 0.20 mg/cm²</span>');
  eq('one naming shared files', P.admNearHeadline({ headline: { kind: 'files', shared: 8, of: 22 } }),
     '<span class="hl">8 of 22 file names shared</span>');
  eq('one naming none', P.admNearHeadline({ headline: { kind: 'files', shared: 0, of: 11 } }),
     '<span class="hl">no file names shared</span>');
  const cmp = { comparison: { agreed: 81, differed: 9, inputs: [{ input: 'loading', label: 'Cathode Pt loading', same: false }],
                              explained: { input: 'loading', label: 'Cathode Pt loading', count: 9, ratios: [2] } },
                files: { a: 24, b: 24, shared: 24, contained: true } };
  eq('the verdict when the setting explains every difference', P.admNearVerdict(nm, cmp),
     '<b>Likely the same data, analysed twice with a different Pt loading.</b> All 24 input file names match, and every '
     + 'result agrees exactly except the 9 that depend on the Pt loading.');
  cmp.comparison.explained.count = 4;
  eq('when it explains some', P.admNearVerdict(nm, cmp),
     '<b>The same input files, analysed with different settings.</b> All 24 input file names match; 81 results agree '
     + 'exactly and 9 differ, 4 of them by exactly the Pt loading\'s ratio.');
  eq('names alike', P.admNearVerdict({ class: 'names' }, { comparison: { agreed: 2, differed: 23, inputs: [] },
                                                          files: { a: 9, b: 9, shared: 3, contained: false } }),
     '<b>Names alike, but the data differ.</b> 2 results agree exactly and 23 differ. 3 of 9 input file names are in both.');
  eq('different data', P.admNearVerdict({ class: 'data' }, { comparison: { agreed: 1, differed: 89, inputs: [] },
                                                            files: { a: 1, b: 1, shared: 0, contained: false } }),
     '<b>Different data that share 1 value.</b> No input file names are shared.');
}

checks(PAGE);

const PAGE_MUTANTS = [
  ['a run date without the separator after it', '/^(\\d{2})(\\d{2})(\\d{2})(?=[_\\-]|$)/', '/^(\\d{2})(\\d{2})(\\d{2})/'],
  ['a run date that is no date', "  return (t.getUTCFullYear() === y && t.getUTCMonth() === mo - 1 && t.getUTCDate() === d)",
   "  return (true)"],
  ['a number without its second place', "return /\\.\\d$/.test(s) ? s + '0' : s;", 'return s;'],
  ['one entry may merge', "  if (inc.length < 2) return { ok: false, msg: 'Tick at least two entries to merge.' + left };", ''],
  ['marked pairs ignored', '  const marked = (g.marked || []).find(p => p.every(k => s.include.has(k)));',
   '  const marked = null;'],
  ['the name of an entry left out', '  } else if (!inc.some(m => m.sample_name === name)) {', '  } else if (false) {'],
  ['two groups under one name', "  if (twice) return { ok: false, msg: `Group ${twice.n} keeps that name too",
   "  if (false) return { ok: false, msg: `Group ${twice.n} keeps that name too"],
  ['a new name clashing with the group\'s own', '  if (ADM_SAMPLES.some(x => x.sample_name === name && !mine.has(x.key))) {',
   '  if (ADM_SAMPLES.some(x => x.sample_name === name)) {'],
  ['new names not checked by the rename\'s rules', '  const bad = sampleNameError(name);\n  if (bad) return bad;', ''],
  ['every member sent', "    const spec = { keys: g.members.filter(m => s.include.has(m.key)).map(m => m.key),",
   "    const spec = { keys: g.members.map(m => m.key),"],
  ['a new name sent as an existing one', "    if (s.name === '__new__') spec.new_name = true;", ''],
  ['a preference for an entry left out sent',
   '    if (s.prefer && s.include.has(s.prefer) && !admDupDurability(g)) spec.prefer = s.prefer;',
   '    if (s.prefer && !admDupDurability(g)) spec.prefer = s.prefer;'],
  ['a durability group\'s preference sent',
   '    if (s.prefer && s.include.has(s.prefer) && !admDupDurability(g)) spec.prefer = s.prefer;',
   '    if (s.prefer && s.include.has(s.prefer)) spec.prefer = s.prefer;'],
  ['values from the oldest', '  return admNewest(inc).key;', '  return inc[0].key;'],
  ['the preference ignored', '  if (s.prefer && s.include.has(s.prefer) && !admDupDurability(g)) return s.prefer;\n', ''],
  ['a durability group\'s preference honoured',
   '  if (s.prefer && s.include.has(s.prefer) && !admDupDurability(g)) return s.prefer;',
   '  if (s.prefer && s.include.has(s.prefer)) return s.prefer;'],
  ['a tie on time to the first', 'const admNewest = ms => ms.reduce((a, b) => (admStamp(b) > admStamp(a) ? b : a));',
   'const admNewest = ms => ms.reduce((a, b) => (String(b.timestamp) > String(a.timestamp) ? b : a));'],
  ['an entry in two ticked groups', '  if (shared) {\n    const m = shared.members', '  if (false) {\n    const m = shared.members'],
  ['the bin kept always the newest\'s', "  const where = vf === admNewest(inc).key ? 'the newest entry\\'s bin'",
   "  const where = true ? 'the newest entry\\'s bin'"],
  ['units of entries left out counted', "  inc.forEach(m => (m.unit_keys || []).forEach(u => units.add(u.join('\\u0000'))));",
   "  g.members.forEach(m => (m.unit_keys || []).forEach(u => units.add(u.join('\\u0000'))));"],
  ['the explanation claimed when it covers some', "    + (all ? `, all from the ${ADM_SHORT[ex.input] || ex.label}` : '');",
   "    + (ex ? `, all from the ${ADM_SHORT[ex.input] || ex.label}` : '');"],
  ['the headline the wrong way round', "    return `<span class=\"hl warn\">${escapeHtml(h.label)} ${escapeHtml(admNum(h.a))} → `\n      + `${escapeHtml(admNum(h.b))}",
   "    return `<span class=\"hl warn\">${escapeHtml(h.label)} ${escapeHtml(admNum(h.b))} → `\n      + `${escapeHtml(admNum(h.a))}"],
  ['the verdict claims what the setting does not explain', '    if (ex && ex.count === cmp.differed) {', '    if (ex) {'],
];
quiet = true;
for (const [label, a, b] of PAGE_MUTANTS) {
  const n = PAGE.split(a).length - 1;
  if (n !== 1) { quiet = false; eq('page mutant anchor found once: ' + label, n, 1); quiet = true; continue; }
  failed = false;
  try { checks(PAGE.replace(a, () => b)); } catch (e) { failed = true; }   // a mutant that throws is caught too
  quiet = false;
  eq('page mutant caught: ' + label, failed, true);
  quiet = true;
}
quiet = false;
console.log(`${pass} passed, ${fail} failed`);
if (fail) process.exitCode = 1;
