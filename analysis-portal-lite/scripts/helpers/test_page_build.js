/* Offline harness for the cell build on the Analysis form (app/templates/index.html; December 2026): the page's own
   functions, taken from its source and run headless. A stored sample's build from the index entries (sbStoredOf) and
   its folded line (sbSummaryLines, sbFromText); what a run sends of the build (sbSendParams); which new samples are
   asked for theirs, and what the ask says beside the stand's (sbNeedingBuild, sbAskText, standAskText); who takes
   Multi-Sample's shared build (sbSharedSplit, sbSharedText); what each field suggests (sbSuggest); the table
   (sbTableHtml), on the form and in Admin, and the fill's part in it (lkFillPlan, lkBoxLines). Then small breaks of them that these checks must
   catch. Every name and number is invented.

   Run:  node scripts/helpers/test_page_build.js */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const PAGE = fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'templates', 'index.html'), 'utf8');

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

const CONSTS = ['SB_FORM', 'SB_ADMIN', 'SB_ROWS', 'SB_SIDES', 'SB_GAS', 'SB_BARE', 'SB_LOT_OF', 'SB_LAYER_OF', 'SB_MAX', 'LK_MONTHS', 'LK_NEVER',
                'LK_DURABILITY'];
const FNS = ['sbKey', 'sbBuildFields', 'sbEntered', 'sbLoadingEntered', 'sbEnteredIn', 'sbFieldName', 'lkFormFields', 'sbBare', 'sbText', 'sbUnits', 'sbStoredOf', 'sbSummaryLines',
             'sbFromText', 'sbSendParams', 'sbRecorded', 'sbKeptOf', 'sbToSend', 'sbPutSent', 'sbPutOver', 'sbSame', 'sbFollowed', 'sbStoredNow', 'sbInSight', 'sbTexts', 'sbTold', 'sbNeedingBuild', 'sbAskText', 'sbSharedSplit', 'sbSharedText', 'sbSuggest',
             'sbSuggestWrap', 'sbTableHtml', 'sbFirstLayer', 'sbCellHtml', 'sbTextHtml', 'admCbEmptyHtml', 'standAskText', 'paramFieldHtml', 'runKey', 'lkFieldWords',
             'lkValueText', 'lkAnd', 'lkDay', 'lkDate', 'lkPerson', 'lkResultsWord', 'lkFillPlan', 'lkBoxLines'];

function load(page) {
  // The page's own esc (a div's textContent read back as markup) escapes &, < and > only.
  const src = 'function esc(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }\n'
    + 'var scriptDefs = this.defs, SB_SENT = {};\n'
    + CONSTS.map(n => constSrc(page, n)).join('\n') + '\n' + FNS.map(n => fnSrc(page, n)).join('\n') + '\n'
    + `this.out = { ${FNS.join(', ')}, SB_ROWS, SB_ADMIN, sentBefore: o => { SB_SENT = o; } };`;
  const ctx = { defs: { 'FC Durability': { params: FC }, 'Electrolyzer Pol Curve': { params: ELX } } };
  vm.runInNewContext(src, ctx);
  return ctx.out;
}

// ── the forms, as /api/scripts gives them (scripts._build_fields) ──
const text = (key, label) => ({ key, label, type: 'text', default: '', group: 'build' });
const layer = (key, label, ls, def) => ({ key, label, type: 'select', default: def || ls[0], group: 'build',
                                     options: ls.map(x => ({ value: x, label: x })) });
const buildFields = (anodeLayers, metal, loading) => [
  text('membrane', 'Base Membrane'), text('membrane_lot', 'Base Membrane Lot'),
  layer('anode_layer', 'Anode Layer', anodeLayers), text('anode_type', 'Anode Type'), text('anode_lot', 'Anode Lot'),
  text('anode_tape', 'Anode Catalyst Tape'), text('anode_tape_lot', 'Anode Catalyst Tape Lot'),
  { key: 'anode_loading', label: `Anode Catalyst Loading (mg ${metal}/cm²)`, type: 'number', default: '', step: 0.01,
    min: 0, group: 'build' },
  layer('cathode_layer', 'Cathode Layer', ['GDL', 'GDE'], 'GDE'), text('cathode_type', 'Cathode Type'),
  text('cathode_lot', 'Cathode Lot'), text('cathode_tape', 'Cathode Catalyst Tape'),
  text('cathode_tape_lot', 'Cathode Catalyst Tape Lot'),
  Object.assign({ key: 'loading', label: 'Cathode Catalyst Loading (mg Pt/cm²)', type: 'number', group: 'build' }, loading),
];
const FC = [
  { key: 'sample_name', label: 'Sample Name', type: 'text', default: '', group: 'sample' },
  { key: 'image_format', label: 'Image Format', type: 'select', default: 'png', options: [{ value: 'png', label: 'PNG' }] },
  { key: 'stand', label: 'Test Stand', type: 'select', default: 'keep', group: 'sample',
    options: [{ value: 'keep', label: 'Keep stored stand' }, { value: 'FCTS 2', label: 'FCTS 2' }] },
  { key: 'geo_area', label: 'Geometric Area (cm²)', type: 'number', default: 5, group: 'sample' },
  ...buildFields(['GDL', 'GDE'], 'Pt', { default: 0.4, step: 0.01, min: 0.01, max: 10 }),
  { key: 'ocv_threshold', label: 'OCV Death Threshold (V)', type: 'number', default: 0.7 },
];
const ELX = [
  { key: 'sample_name', label: 'Sample Name', type: 'text', default: '', group: 'sample' },
  { key: 'geo_area', label: 'Geometric Area (cm²)', type: 'number', default: 25, group: 'sample' },
  ...buildFields(['PTL', 'PTE'], 'Ir', { default: '', step: 0.01, min: 0 }),
  { key: 'eis_ref_voltage', label: 'EIS Reference Voltage (V)', type: 'number', default: 1.25 },
];
const OLD = [{ key: 'sample_name', label: 'Sample Name', type: 'text' },
             { key: 'loading', label: 'Cathode Pt Loading (mg/cm²)', type: 'number' }];

const B1 = { values: { membrane: 'BM-15R', membrane_lot: 'ML-2611-04', anode_layer: 'GDL', anode_type: 'GDL-C230',
                       anode_lot: 'GL-2609-12', anode_tape: 'CT-Pt10-03', anode_tape_lot: 'CTL-2610-07',
                       anode_loading: 0.1, cathode_layer: 'GDE', cathode_type: 'GDE-P40', cathode_lot: 'GE-2610-03',
                       loading: 0.2 },
             at: '2026-12-18T15:10:00Z', script: 'FC Durability' };
const entry = (name, ts, build, extra) => Object.assign({ sample_name: name, timestamp: ts, bin_id: 'K-' + name + ts.slice(8, 10),
                                                         job_id: 'J-' + name }, build ? { build } : {}, extra || {});
const RUNS = [
  entry('261221_BX7-S2', '2026-12-18T15:10:00Z', B1),
  entry('261221_BX7-S1', '2026-12-17T10:00:00Z'),
  entry('261221_BX7-S4', '2026-12-16T10:00:00Z', { values: { loading: 0.2 }, at: '2026-12-16T10:00:00Z' }),
  entry('261221_BX7-S5', '2026-12-15T10:00:00Z', { values: { anode_layer: 'GDL', cathode_layer: 'GDE' } }),
  entry('261221_BX7-S6', '2026-12-10T10:00:00Z', { values: { membrane: 'BM-12' } }),
  entry('261221_BX7-S6', '2026-12-19T10:00:00Z', { values: { membrane: 'BM-15R', membrane_lot: '', anode_type: '  ' } }),
  entry('261221_BX7-S7', '2026-12-14T10:00:00Z', { values: 'garbage' }),
  entry('261221_BX7-S8', '2026-12-13T10:00:00Z', 'garbage'),
];
const PT = { anode: 'mg Pt/cm²', cathode: 'mg Pt/cm²' };
const LABEL = s => ({ 'FC Durability': 'Fuel Cell Durability', 'Fuel Cell Full Analysis': 'Fuel Cell Performance Analysis' })[s] || s;
const NOW = new Date('2026-12-21T12:00:00Z');

function checks(page) {
  const G = load(page);

  // ── the keys ──
  eq('a side\'s keys, the cathode\'s loading its old one', [G.sbKey('anode', 'type'), G.sbKey('cathode', 'tape_lot'),
     G.sbKey('anode', 'loading'), G.sbKey('cathode', 'loading')], ['anode_type', 'cathode_tape_lot', 'anode_loading', 'loading']);
  eq('the table\'s rows, in order', G.SB_ROWS.map(r => r[1]),
     ['Layer', 'Type', 'Lot', 'Catalyst Tape', 'Catalyst Tape Lot', 'Catalyst Loading']);
  eq('a form\'s build fields', G.sbBuildFields(FC).map(f => f.key).length, 14);
  eq('none on a form without', G.sbBuildFields(OLD), []);
  eq('what makes a build: not a layer, not the cathode\'s loading',
     ['membrane', 'anode_layer', 'cathode_layer', 'anode_loading', 'loading', 'cathode_tape_lot'].map(G.sbEntered),
     [true, false, false, true, false, true]);
  eq('bare layers: a GDE and a PTE, however written', ['GDE', 'pte', ' gde ', 'GDL', 'PTL', '', undefined].map(G.sbBare),
     [true, true, true, false, false, false, false]);
  eq('the loading\'s units, from the labels', [G.sbUnits(FC), G.sbUnits(ELX)],
     [{ anode: 'mg Pt/cm²', cathode: 'mg Pt/cm²' }, { anode: 'mg Ir/cm²', cathode: 'mg Pt/cm²' }]);
  eq('no units on a form without a loading', G.sbUnits([]), { anode: '', cathode: '' });

  // ── a stored build ──
  const s2 = G.sbStoredOf('261221_BX7-S2', RUNS);
  eq('a stored build: its values, where and when it came from, its key',
     [s2.values, s2.at, s2.script, s2.key], [B1.values, B1.at, 'FC Durability', 'K-261221_BX7-S218']);
  eq('found by the name trimmed', G.sbStoredOf('  261221_BX7-S2 ', RUNS).values.membrane, 'BM-15R');
  eq('none: a name not stored, no name, a sample with no build',
     [G.sbStoredOf('261221_BX7-S9', RUNS), G.sbStoredOf('', RUNS), G.sbStoredOf(null, RUNS), G.sbStoredOf('261221_BX7-S1', RUNS)],
     [null, null, null, null]);
  eq('none: a loading alone, layers alone', [G.sbStoredOf('261221_BX7-S4', RUNS), G.sbStoredOf('261221_BX7-S5', RUNS)],
     [null, null]);
  eq('the newest of two entries with one name; its empty values dropped', G.sbStoredOf('261221_BX7-S6', RUNS).values,
     { membrane: 'BM-15R' });
  eq('a build that isn\'t one', [G.sbStoredOf('261221_BX7-S7', RUNS), G.sbStoredOf('261221_BX7-S8', RUNS),
                                 G.sbStoredOf('261221_BX7-S2', null)], [null, null, null]);

  // ── its line ──
  eq('the folded lines, as the mockup has them', G.sbSummaryLines(B1.values, PT), [
    ['Membrane', 'BM-15R · lot ML-2611-04'],
    ['Anode', 'GDL GDL-C230 · lot GL-2609-12 · tape CT-Pt10-03, lot CTL-2610-07 · 0.1 mg Pt/cm²'],
    ['Cathode', 'GDE GDE-P40 · lot GE-2610-03 · 0.2 mg Pt/cm²']]);
  eq('a bare side\'s stray tape not shown', G.sbSummaryLines({ cathode_layer: 'GDE', cathode_type: 'GDE-P40',
                                                              cathode_tape: 'CT-9', cathode_tape_lot: 'CTL-9' }, PT),
     [['Cathode', 'GDE GDE-P40']]);
  eq('a tape lot without its tape; a tape without its lot', G.sbSummaryLines({ anode_layer: 'PTL', anode_tape_lot: 'CTL-1',
                                                                             cathode_tape: 'CT-2' }, PT),
     [['Anode', 'PTL · tape lot CTL-1'], ['Cathode', 'tape CT-2']]);
  eq('a membrane lot alone', G.sbSummaryLines({ membrane_lot: 'ML-1' }, PT), [['Membrane', 'lot ML-1']]);
  eq('an electrolyzer\'s units; numbers as the form shows them', G.sbSummaryLines(
    { anode_layer: 'PTE', anode_type: 'PTE-Ir20', anode_loading: 2, loading: 0.30000000000000004 },
    { anode: 'mg Ir/cm²', cathode: 'mg Pt/cm²' }), [['Anode', 'PTE PTE-Ir20 · 2 mg Ir/cm²'], ['Cathode', '0.3 mg Pt/cm²']]);
  eq('a loading of 0, a loading as text, no units', G.sbSummaryLines({ anode_loading: 0, loading: '0.25' }, {}),
     [['Anode', '0 mg/cm²'], ['Cathode', '0.25 mg/cm²']]);
  eq('nothing: no lines', [G.sbSummaryLines({}, PT), G.sbSummaryLines(null, PT)], [[], []]);
  eq('where it came from', [G.sbFromText(s2, LABEL), G.sbFromText({ at: B1.at }, LABEL),
                            G.sbFromText({ script: 'Fuel Cell Full Analysis' }, LABEL), G.sbFromText(null)],
     ['from its Fuel Cell Durability run of 18 Dec 2026', 'from its run of 18 Dec 2026',
      'from its Fuel Cell Performance Analysis run', 'from its run']);

  // ── one set in Admin ──
  const ADMIN = [entry('261221_BX7-S2', '2026-12-18T15:10:00Z', { values: B1.values, at: '2026-12-21T16:00:00Z', admin: true }),
                 entry('261221_EL5-A3', '2026-12-18T15:10:00Z', { values: { cathode_layer: 'GDE', loading: 0.4 }, at: '2026-12-21T16:00:00Z', admin: true })];
  const set = G.sbStoredOf('261221_BX7-S2', ADMIN);
  eq('a build Admin set: by no script, and it says where it came from', [set.admin, set.script, G.sbFromText(set, LABEL),
     G.sbFromText({ admin: true }), s2.admin], [true, '', 'from an Admin edit of 21 Dec 2026', 'from an Admin edit', false]);
  eq('…an electrolyzer\'s loading alone is one: Admin sets no fuel cell\'s', (G.sbStoredOf('261221_EL5-A3', ADMIN) || {}).values,
     { cathode_layer: 'GDE', loading: 0.4 });
  eq('…kept as stored like any other', G.sbKeptOf('261221_BX7-S2', ADMIN, ADMIN, false).values.membrane, 'BM-15R');

  // ── what a run sends ──
  const form = { sample_name: '261221_BX7-S2', stand: 'keep', geo_area: '5', membrane: 'BM-99', membrane_lot: 'ML-9',
                 anode_layer: 'GDL', anode_type: 'GDL-X', anode_lot: '', anode_tape: '', anode_tape_lot: '',
                 anode_loading: '', cathode_layer: 'GDL', cathode_type: '', cathode_lot: '', cathode_tape: 'CT-1',
                 cathode_tape_lot: '', loading: '0.4', ocv_threshold: '0.7' };
  const before = JSON.stringify(form);
  const kept = G.sbSendParams(form, FC, s2, false);
  eq('a build kept as stored: nothing of it sent, so the store keeps it as it is, but a fuel cell\'s loading, the stored one',
     ['membrane', 'membrane_lot', 'anode_layer', 'anode_type', 'anode_tape_lot', 'anode_loading', 'cathode_layer',
      'cathode_type', 'loading'].map(k => kept[k] === undefined ? 'none' : kept[k]),
     ['', '', 'none', '', '', '', 'none', '', '0.2']);
  eq('…the tapes too', [kept.cathode_tape, kept.cathode_tape_lot, kept.anode_tape], ['', '', '']);
  const elxKept = G.sbSendParams({ membrane: 'BM-X', loading: '0.35', anode_layer: 'PTL', cathode_layer: 'GDE' }, ELX,
                                 { values: { membrane: 'BM-50E', loading: 0.3 } }, false);
  eq('…an electrolyzer\'s loading too, which is the build\'s alone', [elxKept.membrane, elxKept.loading,
     'anode_layer' in elxKept, 'cathode_layer' in elxKept], ['', '', false, false]);
  eq('the rest of the form as it was', [kept.sample_name, kept.stand, kept.geo_area, kept.ocv_threshold],
     ['261221_BX7-S2', 'keep', '5', '0.7']);
  eq('the form\'s own values not touched', JSON.stringify(form), before);
  const noLoad = G.sbSendParams(form, FC, { values: { membrane: 'BM-15R' } }, false);
  eq('a stored build with no loading: the form\'s sent, nothing else, no layers',
     [noLoad.loading, noLoad.membrane, noLoad.anode_type, 'anode_layer' in noLoad, 'cathode_layer' in noLoad],
     ['0.4', '', '', false, false]);
  const opened = G.sbSendParams(form, FC, s2, true);
  eq('Change opened it: the form\'s', [opened.membrane, opened.anode_type, opened.cathode_tape, opened.loading],
     ['BM-99', 'GDL-X', 'CT-1', '0.4']);
  const fresh = G.sbSendParams(Object.assign({}, form, { cathode_layer: 'GDE' }), FC, null, false);
  eq('a bare side\'s tape and its lot go', [fresh.cathode_tape, fresh.cathode_tape_lot], ['', '']);
  eq('a side with nothing else loses its layer (the cathode\'s loading isn\'t something entered)',
     ['anode_layer' in fresh, 'cathode_layer' in fresh], [true, false]);
  const loadOnly = G.sbSendParams(Object.assign({}, form, { anode_type: '', anode_loading: '0.05' }), FC, null, false);
  eq('an anode loading alone keeps the anode\'s layer', 'anode_layer' in loadOnly, true);
  eq('a form without a build: as it was', G.sbSendParams({ loading: '0.2', x: '1' }, OLD, s2, false), { loading: '0.2', x: '1' });
  const elx = G.sbSendParams({ anode_layer: 'PTE', anode_type: 'PTE-1', anode_tape: 'CT-3', cathode_layer: 'GDL' }, ELX, null, false);
  eq('an electrolyzer\'s PTE has no tape either', [elx.anode_tape, 'cathode_layer' in elx], ['', false]);

  // ── what a run keeps, as the form shows it (sbKeptOf) ──
  const now = [entry('261221_BX7-S2', '2026-12-20T09:00:00Z', { values: Object.assign({}, B1.values, { membrane_lot: 'ML-2612-01' }),
                                                               at: '2026-12-20T09:00:00Z', script: 'Fuel Cell Full Analysis' })];
  eq('folded: the build the store holds now', G.sbKeptOf('261221_BX7-S2', RUNS, now, false).values.membrane_lot, 'ML-2612-01');
  eq('folded, the store not read in time: the one shown', G.sbKeptOf('261221_BX7-S2', RUNS, null, false).values.membrane_lot,
     'ML-2611-04');
  eq('folded, the store holding none now: still the one shown, not the table under it',
     G.sbKeptOf('261221_BX7-S2', RUNS, [], false).values.membrane_lot, 'ML-2611-04');
  eq('Change opened it: none kept', G.sbKeptOf('261221_BX7-S2', RUNS, now, true), null);
  eq('shown open, the stored samples not read when it was drawn: none kept, the table as shown',
     G.sbKeptOf('261221_BX7-S2', [], now, false), null);
  eq('a stored sample with no build: none', G.sbKeptOf('261221_BX7-S1', RUNS, RUNS, false), null);
  const bare = [entry('261221_BX7-S2', '2026-12-18T15:10:00Z', { values: { membrane: 'BM-12' }, admin: true })];
  eq('shown with no loading, one stored since: the form\'s, in sight as the run\'s, stays the run\'s', [G.sbKeptOf('261221_BX7-S2', bare, now, false).values.loading, now[0].build.values.loading], [undefined, 0.2]);
  eq('…the rest as the store holds it', G.sbKeptOf('261221_BX7-S2', bare, now, false).values.membrane_lot, 'ML-2612-01');

  // ── a table that follows the store (sbFollowed, sbPutSent, sbPutOver) ──
  const N2 = '261221_BX7-S2', N1 = '261221_BX7-S1', N9 = '261221_BX7-S9';
  const T0 = G.sbTexts(B1.values, FC), put0 = { name: N2, seen: T0, base: T0, out: [], past: [], asOf: 0 };
  const has = change => { const v = Object.assign({}, B1.values, change); Object.keys(v).forEach(k => { if (v[k] === null) delete v[k]; }); return { values: v }; };
  {
    // A table as it goes: typed in, read against the store (begun then, or at `begin`), sent, its runs over.
    let clock = 0;
    const Table = () => { let texts = Object.assign({}, T0), put = put0, last = T0, began = 0; const runs = [];
      const t = { type: (k, v) => { texts[k] = v; return t; }, begin: () => { began = ++clock; return t; },
                  read: (stored, leave) => { const at = began || ++clock; began = 0; const r = G.sbFollowed(texts, G.sbPutOver(put, at), stored, FC, leave); Object.assign(texts, r.take); put = Object.assign(r.put, { asOf: at }); last = G.sbTexts(stored.values, FC); return t; },
                  sent: (more, unread) => { runs.push({ texts: Object.assign({}, texts, more) }); put = G.sbPutSent(put, runs[runs.length - 1], unread ? null : last); return t; },
                  over: (stored, i) => { runs[i || 0].over = { stored, at: ++clock }; return t; }, of: (...ks) => ks.map(k => texts[k]), out: () => G.sbPutOver(put, ++clock).out.length }; return t; };
    eq('stored otherwise by another: taken; a field typed stays; one emptied is one typed', Table().type('anode_lot', 'MINE').type('membrane', '').read(has({ membrane_lot: 'NEW', anode_lot: 'THEIRS', membrane: 'BM-9' })).of('membrane_lot', 'anode_lot', 'membrane'), ['NEW', 'MINE', '']);
    eq('taken again as it changes again', Table().read(has({ membrane_lot: 'NEW' })).read(has({ membrane_lot: 'NEWER' })).of('membrane_lot'), ['NEWER']);
    eq('…or back', Table().read(has({ membrane_lot: 'NEW' })).read(has({})).of('membrane_lot'), ['ML-2611-04']);
    eq('0.10 typed for 0.1 is no change by hand', Table().type('anode_loading', '0.10').read(has({ anode_loading: 0.3 })).of('anode_loading'), ['0.3']);
    eq('…but 010 is another lot than 10', Table().read(has({ anode_lot: '010' })).type('anode_lot', '10').read(has({ anode_lot: 'X' })).of('anode_lot'), ['10']);
    // A mistake sent, then put right. Its run is stored: read before the page hears of it, or after (over).
    const wrong = () => Table().type('loading', '0.9').type('membrane_lot', 'WRONG').sent();
    const twice = () => wrong().type('loading', '0.2').sent();
    const landed = has({ loading: 0.9, membrane_lot: 'WRONG' }), righted = has({ loading: 0.9, membrane_lot: 'RIGHT' });
    eq('put right in the table before its run is stored: stays right after', [wrong().type('loading', '0.2').read(landed), wrong().type('loading', '0.2').over(true).read(landed)].map(t => t.of('loading')[0]), ['0.2', '0.2']);
    eq('…or after', [wrong().read(landed).type('loading', '0.2').read(landed), wrong().over(true).type('loading', '0.2').read(landed)].map(t => t.of('loading')[0]), ['0.2', '0.2']);
    eq('…or sent again before the first is stored: the first, stored, isn\'t news', [wrong().type('loading', '0.2').sent().read(landed), wrong().type('loading', '0.2').sent().over(true).read(landed),
      wrong().type('loading', '0.2').sent().read(landed).over(true).read(landed)].map(t => t.of('loading', 'membrane_lot')), [['0.2', 'WRONG'], ['0.2', 'WRONG'], ['0.2', 'WRONG']]);
    eq('put right in Admin once stored: taken', [wrong().read(landed).read(righted), wrong().over(true).read(righted), wrong().read(landed).over(true).read(righted)].map(t => t.of('loading', 'membrane_lot')), [['0.9', 'RIGHT'], ['0.9', 'RIGHT'], ['0.9', 'RIGHT']]);
    eq('…or while it is analysed: taken then, and there once it is stored', [wrong().read(has({ membrane_lot: 'RIGHT' })), wrong().read(has({ membrane_lot: 'RIGHT' })).over(true).read(righted)].map(t => t.of('membrane_lot', 'loading')), [['RIGHT', '0.9'], ['RIGHT', '0.9']]);
    eq('…and put back to what was sent, after: taken too', [wrong().over(true).read(landed).read(righted).read(landed), wrong().read(has({ membrane_lot: 'RIGHT' })).over(true).read(righted).read(landed)].map(t => t.of('membrane_lot')[0]), ['WRONG', 'WRONG']);
    // Two runs out, the first stored and gone by: what it sent, stored again, is news to the second's table.
    const first = () => Table().type('anode_lot', 'A').sent().read(has({ anode_lot: 'B' })).sent();
    eq('…what an earlier run sent, once that is long stored: taken, with a later one out', first().over(true, 0).read(has({ anode_lot: 'B' })).read(has({ anode_lot: 'A' })).of('anode_lot'), ['A']);
    eq('…but not as it may be that run\'s coming back', [first().read(has({ anode_lot: 'A' })), first().over(true, 0).read(has({ anode_lot: 'A' }))].map(t => t.of('anode_lot')[0]), ['B', 'B']);
    eq('an edit of something else before the run is stored: what was sent stays', wrong().read(has({ anode_lot: 'EDIT' })).of('loading', 'membrane_lot', 'anode_lot'), ['0.9', 'WRONG', 'EDIT']);
    eq('typed since the run went: for the next', wrong().type('anode_lot', 'NEXT').over(true).read(landed).of('anode_lot', 'membrane_lot'), ['NEXT', 'WRONG']);
    eq('a run that failed: what it sent is by hand again, whatever is stored since', wrong().over(false).read(has({ membrane_lot: 'THEIRS', anode_lot: 'EDIT' })).of('loading', 'membrane_lot', 'anode_lot'), ['0.9', 'WRONG', 'EDIT']);
    eq('…of two, the later: by hand against the one still out', wrong().type('anode_lot', 'SECOND').sent().over(false, 1).read(has({ anode_lot: 'EDIT', membrane_lot: 'RIGHT' })).of('anode_lot', 'membrane_lot', 'loading'), ['SECOND', 'RIGHT', '0.9']);
    eq('…of two, the earlier: the later\'s stands', wrong().type('anode_lot', 'SECOND').sent().over(false, 0).over(true, 1).read(has({ loading: 0.9, membrane_lot: 'WRONG', anode_lot: 'EDIT' })).of('anode_lot', 'membrane_lot'), ['EDIT', 'WRONG']);
    const byAll = t => t.read(has({ loading: 0.2, membrane_lot: 'WRONG', anode_lot: 'EDIT' })).of('loading', 'membrane_lot', 'anode_lot');
    eq('two over before the store is read again: the same in whichever order', [byAll(twice().over(true, 0).over(true, 1)), byAll(twice().over(true, 1).over(true, 0)), byAll(twice().over(true, 0).over(false, 1)), byAll(twice().over(false, 1).over(true, 0))],
      Array(4).fill(['0.2', 'WRONG', 'EDIT']));
    // A read begun before a run was over, and answered after: it may have the run, or not. It is still out for it.
    const during = (stored, has_) => wrong().begin().over(stored).read(has_);
    eq('a read begun before a run was over: what the run sent is no news in it, nor missing from it', [during(true, has({})), during(true, landed), during(true, has({})).read(landed)].map(t => t.of('loading', 'membrane_lot')), Array(3).fill(['0.9', 'WRONG']));
    eq('…one lost meanwhile is in no read: what it sent is by hand in this one too, and an edit in it is taken', [wrong().begin().over(false).read(has({ membrane_lot: 'THEIRS', anode_lot: 'EDIT' })), Table().sent({}, true).begin().over(false).read(has({ anode_lot: 'EDIT' }))]
      .map(t => t.of('membrane_lot', 'anode_lot')), [['WRONG', 'EDIT'], [T0.membrane_lot, 'EDIT']]);
    eq('…an edit in it is, and stays once the next has the run too', [during(true, has({ anode_lot: 'EDIT' })), during(true, has({ anode_lot: 'EDIT' })).read(has({ anode_lot: 'EDIT', loading: 0.9, membrane_lot: 'WRONG' }))].map(t => t.of('anode_lot', 'membrane_lot')), [['EDIT', 'WRONG'], ['EDIT', 'WRONG']]);
    eq('…sent again on it, put right: right it stays', [has({}), landed].map(x => wrong().type('loading', '0.2').begin().over(true).read(x).sent().read(landed).of('loading')[0]), ['0.2', '0.2']);
    eq('…and one put right in Admin since is taken with the next', during(true, has({})).read(righted).of('membrane_lot'), ['RIGHT']);
    // Between two of its runs the store's own changes: a run that failed puts back what the table held before it, those with it.
    const between = () => wrong().read(has({ membrane_lot: 'RIGHT' })).type('anode_lot', 'SECOND').sent();
    eq('taken from the store between two runs, the second lost: still the store\'s', [between().over(false, 1).read(has({ membrane_lot: 'NEWER' })), between().over(false, 1).over(true).read(has({ membrane_lot: 'NEWER', loading: 0.9 }))]
      .map(t => t.of('membrane_lot', 'anode_lot', 'loading')), [['NEWER', 'SECOND', '0.9'], ['NEWER', 'SECOND', '0.9']]);
    eq('two lost, in either order: what was typed is by hand, all of it', [[0, 1], [1, 0]].map(([a, b]) => between().over(false, a).over(false, b).read(has({ membrane_lot: 'NEWER', anode_lot: 'X', loading: 0.7 })).of('membrane_lot', 'anode_lot', 'loading')),
      Array(2).fill(['NEWER', 'SECOND', '0.9']));
    eq('…the first lost, the second out: on its way with that', wrong().type('anode_lot', 'SECOND').sent().over(false, 0).read(has({ membrane_lot: 'RIGHT' })).of('membrane_lot', 'anode_lot', 'loading'), ['RIGHT', 'SECOND', '0.9']);
    eq('…the first lost, the second stored: as the second sent it', between().over(false, 0).over(true, 1).read(has({ membrane_lot: 'RIGHT', anode_lot: 'SECOND', loading: 0.9 })).of('membrane_lot', 'anode_lot', 'loading'), ['RIGHT', 'SECOND', '0.9']);
    eq('one is gone by once it isn\'t stored, or a later one is; none out, none is left', [wrong().out(), wrong().sent().over(true).out(), wrong().sent().over(false).out(), wrong().over(true).out(), wrong().sent().over(true).over(true, 1).out(), wrong().sent().over(true, 1).out(), wrong().sent().sent().over(true, 1).out()], [1, 2, 1, 0, 0, 0, 2]);
    // An Admin edit that says what a run still out says can't be told from it: it is, once the run is over.
    eq('two sent, the later stored first: the first no longer counts, so an edit that says what it sent is one', [twice().over(true, 1).read(has({ loading: 0.2, membrane_lot: 'WRONG' })).read(landed),
      twice().over(true, 1).read(landed).over(true, 0).read(landed), twice().over(true, 1).over(true, 0).read(has({ loading: 0.2, membrane_lot: 'WRONG' }))].map(t => t.of('loading')[0]), ['0.9', '0.9', '0.2']);
    eq('…nor one stored before the last that was, with another out', twice().type('loading', '0.4').sent().over(true, 0).over(true, 1).read(has({ loading: 0.2, membrane_lot: 'WRONG' })).read(landed).of('loading'), ['0.9']);
    eq('…or an edit to what was sent, one since put otherwise', [wrong().read(has({ membrane_lot: 'RIGHT' })).read(has({ membrane_lot: 'WRONG' })),
      wrong().read(has({ membrane_lot: 'RIGHT' })).read(has({ membrane_lot: 'WRONG' })).over(true).read(landed)].map(t => t.of('membrane_lot')[0]), ['RIGHT', 'WRONG']);
    eq('…or the run then failed', wrong().read(has({ membrane_lot: 'RIGHT' })).read(has({ membrane_lot: 'WRONG' })).over(false).read(has({ membrane_lot: 'WRONG' })).of('membrane_lot'), ['WRONG']);
    eq('an edit put back as it was before, with a run out: news again', wrong().read(has({ membrane_lot: 'RIGHT' })).read(has({})).of('membrane_lot', 'loading'), [T0.membrane_lot, '0.9']);
    // The store out of reach as the next one goes out.
    eq('sent again with the store out of reach: what the last one stored sent isn\'t news', [wrong().over(true).type('loading', '0.2').sent({}, true).read(landed),
      wrong().type('loading', '0.5').sent().over(true).over(true, 1).type('loading', '0.2').sent({}, true).read(has({ loading: 0.5, membrane_lot: 'WRONG' }))].map(t => t.of('loading')[0]), ['0.2', '0.2']);
    // …or not readable as it goes: an edit made before is older than the run, and can't be told from one made since.
    const blind = () => Table().type('membrane_lot', 'MINE').sent({}, true).read(has({ membrane_lot: 'EDIT' }));
    eq('sent with the store out of reach: what it has as it is next read isn\'t news, what changes after is', [blind(), blind().read(has({ membrane_lot: 'EDIT' })), blind().read(has({ membrane_lot: 'LATER' })), blind().over(true).read(has({ membrane_lot: 'MINE' })), blind().over(true).read(has({ membrane_lot: 'LATER' })),
      blind().over(false).read(has({ membrane_lot: 'EDIT', anode_lot: 'EDIT' }))].map(t => t.of('membrane_lot', 'anode_lot')), [['MINE', T0.anode_lot], ['MINE', T0.anode_lot], ['LATER', T0.anode_lot], ['MINE', T0.anode_lot], ['LATER', T0.anode_lot], ['MINE', 'EDIT']]);
    eq('…read again by a run that is refused, its loading left: still not known', [Table().type('loading', '0.5').sent({}, true).read(has({}), 'loading').sent().over(false, 1).read(has({})),
      Table().type('loading', '0.5').sent({}, true).read(has({}), 'loading').read(has({}))].map(t => t.of('loading')[0]), ['0.5', '0.5']);
    eq('…read by the next run, which is refused: known since', Table().sent({}, true).read(has({}), 'loading').sent().over(false, 1).read(has({ membrane_lot: 'EDIT' })).of('membrane_lot'), ['EDIT']);
    const lost = () => Table().sent().type('membrane_lot', 'MINE').sent({}, true);
    eq('…with that one lost and another out: judged by what was known before it', [lost().over(false, 1).read(has({ anode_lot: 'EDIT' })), lost().sent().over(false, 1).over(false, 2).read(has({ anode_lot: 'EDIT' })), lost().sent().over(false, 2).over(false, 1).read(has({ anode_lot: 'EDIT' }))]
      .map(t => t.of('membrane_lot', 'anode_lot')), Array(3).fill(['MINE', 'EDIT']));
    eq('a loading sent as 0.90 and stored as 0.9 isn\'t news either', Table().type('loading', '0.90').sent().type('loading', '0.2').sent().read(has({ loading: 0.9 })).of('loading'), ['0.2']);
    // Run leaves the loading in sight, whatever the store has by then: what it sends is newer.
    const theirs = has({ loading: 0.5, membrane_lot: 'THEIRS' });
    eq('a loading stored since, left by Run: no news once the run is out, nor once it is stored', [Table().read(theirs, 'loading').sent().read(theirs), Table().read(theirs, 'loading').sent().read(theirs).over(true).read(has({ membrane_lot: 'THEIRS' }))]
      .map(t => t.of('loading', 'membrane_lot')), [['0.2', 'THEIRS'], ['0.2', 'THEIRS']]);
    eq('…with no run after all (it asked for a stand, or was refused): taken as the list is next read', [Table().read(theirs, 'loading').read(theirs), Table().read(theirs, 'loading').sent().over(false).read(theirs),
      Table().sent().read(theirs, 'loading').sent().over(false, 1).read(theirs)].map(t => t.of('loading')[0]), ['0.5', '0.5', '0.5']);
    // The sample's runs from a table before this one (Keep as stored, then Change again).
    const old = (name, over, texts) => ({ j1: { name, over, texts: texts || Object.assign({}, T0, { loading: '0.9', membrane_lot: 'WRONG' }) } });
    const after = (runs, f) => { G.sentBefore(runs); const got = f(Table()).of('loading', 'membrane_lot'); G.sentBefore({}); return got; };
    eq('a run of an earlier table, stored after this one\'s went: older than it, so no news', [after(old(N2), t => t.sent().read(landed)), after(old(N2), t => t.sent().sent().read(landed))], [['0.2', T0.membrane_lot], ['0.2', T0.membrane_lot]]);
    eq('…once one of this one\'s is stored: news', after(old(N2), t => t.sent().sent().over(true).read(has({})).read(landed)), ['0.9', 'WRONG']);
    eq('…with none of this one\'s out: news, as the store\'s', [after(old(N2), t => t.read(landed)), after(old(N2), t => t.sent().over(false).read(landed))], [['0.9', 'WRONG'], ['0.9', 'WRONG']]);
    eq('…one kept as stored but for its loading: that alone is its', after(old(N2, null, { loading: '0.9' }), t => t.sent().read(has({ loading: 0.9, membrane_lot: null }))), ['0.2', '']);
    eq('…another sample\'s, or one that was over: news, somebody else\'s', [after(old(N1), t => t.sent().read(landed)), after(old(N2, { stored: true, at: 0 }), t => t.sent().read(landed))], [['0.9', 'WRONG'], ['0.9', 'WRONG']]);
    eq('…one heard stored since the read this one\'s went by: none; one lost since: news', [after(old(N2, { stored: true, at: 1 }), t => t.sent().read(landed)), after(old(N2, { stored: false, at: 1 }), t => t.sent().read(landed))], [['0.2', T0.membrane_lot], ['0.9', 'WRONG']]);
    // A bare side's tape is out of sight, and not sent.
    const TAPE = ['anode_layer', 'anode_tape', 'anode_tape_lot'], NONE = { anode_layer: 'GDE', anode_tape: null, anode_tape_lot: null };
    const bare = () => Table().type('anode_layer', 'GDE').sent({ anode_tape: '', anode_tape_lot: '' });
    eq('a layer sent by mistake, then put back: its tape stays, whether its run is stored by then or not', [bare().type('anode_layer', 'GDL').over(true).read(has(NONE)), bare().over(true).read(has(NONE)).type('anode_layer', 'GDL').read(has(NONE)),
      bare().type('anode_layer', 'GDL').sent().over(true).read(has(NONE))].map(t => t.of(...TAPE)), Array(3).fill(['GDL', T0.anode_tape, T0.anode_tape_lot]));
    eq('…put back in Admin: the tape stored with it, not the one left out of sight', bare().over(true).read(has(NONE)).read(has({ anode_tape: 'CT-NEW', anode_tape_lot: null })).of(...TAPE), ['GDL', 'CT-NEW', '']);
    eq('a layer made bare in Admin: a tape typed by hand is there again once it is put back', Table().type('anode_tape', 'CT-HAND').read(has(NONE)).type('anode_layer', 'GDL').of('anode_tape'), ['CT-HAND']);
    const SELF = { texts: T0, over: { stored: true, at: 5 } };
    const user = { name: N2, seen: G.sbTexts({ membrane: 'BM-12' }, FC), base: G.sbTexts({ membrane: 'BM-12' }, FC), out: [], past: [], asOf: 0 };
    const r1 = G.sbFollowed({ membrane: 'BM-12', loading: '0.2' }, user, { values: { membrane: 'BM-13', loading: 0.35 } }, FC);
    eq('put there with no loading: the box\'s is the user\'s, untouched or not', r1.take, { membrane: 'BM-13' });
    const SENT = { over: { stored: true, at: 5 }, texts: Object.assign(G.sbTexts({ membrane: 'BM-13' }, FC), { loading: '0.2' }) };
    eq('…until a run sends it', G.sbFollowed({ membrane: 'BM-13', loading: '0.2' }, G.sbPutOver(G.sbPutSent(r1.put, SENT), 9), { values: { membrane: 'BM-13', loading: 0.5 } }, FC).take, { loading: '0.5' });
    eq('one\'s own run back as it was sent: nothing to take', G.sbFollowed(T0, G.sbPutOver(G.sbPutSent(put0, SELF), 9), has({}), FC).take, {});
    eq('nothing new: nothing taken, and none of what is given is changed', [G.sbFollowed(T0, put0, has({}), FC).take, JSON.stringify(put0.seen) === JSON.stringify(T0), put0.out], [{}, true, []]);
    eq('emptied since: taken, a layer back to the form\'s first', G.sbFollowed(T0, put0, { values: {} }, FC).take, Object.assign(Object.fromEntries(Object.keys(T0).filter(k => T0[k] !== '' && k !== 'loading' && !/_layer$/.test(k)).map(k => [k, '']))));
    eq('no sample of that name any more: null; one with no build: none', [G.sbStoredNow('gone', RUNS), G.sbStoredNow(N1, RUNS), G.sbStoredNow(N2, RUNS).values.membrane], [null, { values: {} }, 'BM-15R']);
  }

  // ── what each run of an upload sends (sbToSend) ──
  {
    const form = (name, more) => Object.assign({ sample_name: name }, T0, more || {});
    const stored = change => RUNS.map(r => (r.sample_name === N2 ? entry(N2, '2026-12-20T09:00:00Z', Object.assign({ at: '2026-12-20T09:00:00Z', admin: true }, has(change))) : r));
    const some = o => ['membrane_lot', 'anode_type', 'anode_layer', 'loading'].map(k => (k in o ? o[k] : 'none sent'));
    const edited = stored({ membrane_lot: 'ML-EDIT', anode_type: 'T-EDIT', loading: 0.35 });
    const read = runs => runs && { runs, at: 99 };
    const send = (runs, fresh, shared) => G.sbToSend(runs, FC, RUNS, read(fresh), shared).map(r => some(r.params));
    const open2 = more => [{ name: N2, params: form(N2, more), open: true, put: put0 }];
    eq('Change open, nothing stored since: the table, with its layers', send(open2(), RUNS), [['ML-2611-04', 'GDL-C230', 'GDL', '0.2']]);
    eq('…an edit stored since: in it, but for what was typed, and the loading in sight', send(open2({ anode_type: 'T-TYPED' }), edited), [['ML-EDIT', 'T-TYPED', 'GDL', '0.2']]);
    eq('…the table as it goes is told, for the form to show and go by', some(G.sbToSend(open2({ anode_type: 'T-TYPED' }), FC, RUNS, read(edited))[0].build), ['ML-EDIT', 'T-TYPED', 'GDL', '0.2']);
    const goes = G.sbToSend(open2({ anode_layer: 'GDE' }), FC, RUNS, read(RUNS))[0];
    eq('…a bare side\'s tape as it goes: none', [goes.build.anode_tape, goes.build.anode_tape_lot, goes.params.anode_tape, goes.build.cathode_lot === goes.params.cathode_lot], ['', '', '', true]);
    eq('…an electrolyzer\'s loading is the build\'s: with the rest', [G.sbInSight(ELX), G.sbInSight(FC)], ['', 'loading']);
    const outRun = { name: N2, texts: Object.assign({}, T0, { membrane_lot: 'ML-SENT' }), over: { stored: true, at: 50 } };
    const sentPut = G.sbPutSent(put0, outRun, T0), lotOf = at => G.sbToSend([{ name: N2, params: form(N2, { membrane_lot: 'ML-SENT' }), open: true, put: sentPut }], FC, RUNS, { runs: RUNS, at }, false)[0].params.membrane_lot;
    eq('…a run of it that ended while the store was read for this one: what that sent goes again, though the read hasn\'t it; one read after, as stored', [lotOf(49), lotOf(51)], ['ML-SENT', 'ML-2611-04']);
    const fills = { name: N2, params: form(N2, { membrane_lot: 'ML-TYPED', anode_type: '', anode_lot: '', anode_tape: '', anode_tape_lot: '', anode_loading: '' }), open: false, put: null, filling: true };
    eq('…stored while its table was being filled in: sent as entered, its cathode loading the one in sight; with shared settings, kept as stored', [send([fills], edited), send([fills], edited, true)], [[['ML-TYPED', '', 'none sent', '0.2']], [['', '', 'none sent', '0.35']]]);
    eq('…the store not read in time, or the sample gone from it: the table as it stood', [send(open2(), null)[0], send(open2(), [])[0]], [['ML-2611-04', 'GDL-C230', 'GDL', '0.2'], ['ML-2611-04', 'GDL-C230', 'GDL', '0.2']]);
    const typed = form(N2, { anode_type: 'T-TYPED' }), was = JSON.stringify(typed);
    G.sbToSend([{ name: N2, params: typed, open: true, put: put0 }], FC, RUNS, read(edited), false);
    eq('…the form\'s own values left alone', JSON.stringify(typed), was);
    eq('folded: nothing of the build, but the loading as stored now', send([{ name: N2, params: form(N2), open: false, put: put0 }], edited), [['', '', 'none sent', '0.35']]);
    const told = (runs, shared) => G.sbToSend(runs, FC, RUNS, read(edited), shared).map(r => [r.open, r.build]);
    eq('what each records is told: folded, the loading alone; a table open whole, what is empty in it too', [
      told([{ name: N2, params: form(N2), open: false, put: put0 }]), told(open2({ anode_type: '' })).map(([o, b]) => [o, Object.keys(b).length, b.anode_type]),
      told([{ name: N2, params: form(N2), open: true, put: put0 }], true)],
      [[[false, { loading: '0.35' }]], [[true, 14, '']], [[false, { loading: '0.35' }]]]);
    // As record.sample_build has it: whole, each part it gives anything of; and with both layers, all of it.
    const blank = Object.fromEntries(FC.concat(ELX).filter(f => f.group === 'build').map(f => [f.key, f.type === 'select' ? f.default : '']));
    const gives = (more, fields) => G.sbToSend([{ name: N9, params: Object.assign({ sample_name: N9 }, blank, { anode_layer: 'GDL' }, more) }], fields || FC, RUNS, read(RUNS), false)[0].build;
    eq('…one entered: the parts it gives, what is empty in them too', [gives({ membrane: 'BM-9 ', loading: '0.2' }), gives({ anode_lot: 'GL-9', loading: '0.2' }), gives({ loading: '0.2' })], [
      { membrane: 'BM-9', membrane_lot: '', loading: '0.2' }, { anode_layer: 'GDL', anode_type: '', anode_lot: 'GL-9', anode_tape: '', anode_tape_lot: '', anode_loading: '', loading: '0.2' }, { loading: '0.2' }]);
    eq('…with both sides given, the whole build: the membrane left empty is emptied', (b => [Object.keys(b).length, b.membrane, b.cathode_lot, b.anode_type, b.cathode_tape])(gives({ anode_type: 'GDL-9', cathode_lot: 'GE-9', loading: '0.2' })), [14, '', 'GE-9', 'GDL-9', '']);
    eq('…a loading left empty: an electrolyzer\'s is emptied with its cathode, or is all there is of it; a fuel cell\'s only with the whole build',
      [gives({ cathode_type: 'GDE-9' }, ELX).loading, gives({ loading: '0.4' }, ELX), 'loading' in gives({ cathode_type: 'GDE-9' }), gives({ cathode_type: 'GDE-9', anode_type: 'GDL-9' }).loading],
      ['', { cathode_layer: 'GDE', cathode_type: '', cathode_lot: '', cathode_tape: '', cathode_tape_lot: '', loading: '0.4' }, false, '']);
    eq('new, or stored with no build: as entered', send([{ name: N9, params: form(N9, { membrane_lot: 'ML-NEW' }) }, { name: N1, params: form(N1, { membrane_lot: 'ML-OWN' }) }], RUNS),
       [['ML-NEW', 'GDL-C230', 'GDL', '0.2'], ['ML-OWN', 'GDL-C230', 'GDL', '0.2']]);
    eq('Multi-Sample, settings per sample: each by its own row', send([{ name: N2, params: form(N2, { anode_type: 'T-ROW' }), open: true, put: put0 }, { name: N9, params: form(N9, { membrane_lot: 'ML-NEW' }), open: false }], edited),
       [['ML-EDIT', 'T-ROW', 'GDL', '0.2'], ['ML-NEW', 'GDL-C230', 'GDL', '0.2']]);
    const row = (n, open) => ({ name: n, params: form(n, { membrane_lot: 'ML-SHARED', loading: '0.27' }), open, put: put0 });
    eq('…shared: the form\'s build to the new one alone, a row\'s Change from before passed over; the loading stored, or the form\'s where there is none',
       send([row(N9), row(N2, true), row(N1)], edited, true), [['ML-SHARED', 'GDL-C230', 'GDL', '0.27'], ['', '', 'none sent', '0.35'], ['', '', 'none sent', '0.27']]);
    const go = page.indexOf("document.getElementById('go').addEventListener('click', async () => {");
    const GO = page.slice(go, page.indexOf('// Determine if we should zip', go));
    eq('Run hands it what Change had open as it was clicked, reads the store first, shows what is taken, and goes by what is sent', [
      'openNow = sbOpenFor(sbText(submittedName)), putNow = SB_PUT;', 'const fillingNow = SB_FILLING, rowNow = editingSampleIdx;', 'const touchedNow = SB_TOUCHED;\n  SB_TOUCHED = new Set();', 'const filling = (name, here) => here && !!fillingNow && fillingNow === sbText(name);', 'openSamples = samples.map(sbRowOpen), putSamples = samples.map(row => (row.sbOpen || {}).put);',
      'open: openSamples[i], put: putSamples[i], filling: filling(m.sample_name, i === rowNow) }))', 'open: openNow, put: putNow, filling: filling(submittedName, true) }];',
      'const at = viewTick(), found = await sbFreshRuns();', 'read = _viewBegan > at ? { runs: _viewRuns, at: _viewBegan } : found && { runs: found, at };', 'const anyOpen = !shared && runs.some(r => r.open);',
      'if (askStand || askBuild || anyOpen) {', 'sbToSend(runs, fields, shownRuns, read, shared)', 'SB_PUT = sbFollow(SB_PUT, read.runs, read.at, formParams, (k, text) => { if (since[k] === formParams[k]) sbPutText(k, text); }, sbInSight(fields));',
      'const table = !multi && toSend[0].open && !!putNow && SB_PUT === putNow;',
      'SB_RUN.sent = runs.map((r, i) => ({ name: sbText(r.name), script, texts: toSend[i].build }));', 'const now = table && fresh && sbStoredNow(SB_PUT.name, fresh);',
      'if (table) SB_PUT = sbPutSent(SB_PUT, SB_RUN.sent[0], now && sbTold(now.values, fields));'].map(x => GO.includes(x)), Array(17).fill(true));
    const END = page.slice(page.indexOf('async function poll(id) {'), page.indexOf('// ── Render job ──'));
    eq('…and hears when it is over: stored, failed, gone, or never sent', [END.includes('sbRunOver(id, stored);\n      if (stored) viewIndexChanged();\n      else {\n        sbGiveBack(SB_SENT[id]);\n        sbSync();\n      }'), END.includes('sbRunOver(id, false);\n      sbGiveBack(SB_SENT[id]);\n      sbSync();'), page.includes('if (SB_RUN) {\n      (SB_RUN.sent || []).forEach(run => sbRunOver(run, false));\n      SB_RUN = null;\n      touchedNow.forEach(k => SB_TOUCHED.add(k));\n      sbSync();\n    }'),
      page.split('lkAfterSubmit([d.job_id]);').length - 1, page.includes('lkAfterSubmit((d.jobs || []).map(j => j.job_id));'),
      page.includes('((SB_RUN && SB_RUN.sent) || []).forEach((run, i) => { SB_SENT[jobIds[i]] = run; });')], [true, true, true, 2, true, true]);
    eq('…once it is sure to go: after what it asks', GO.indexOf('if (needing.length || buildNeeding.length) return;') < GO.indexOf('sbPutSent('), true);
  }

  // ── an electrolyzer's cathode loading is the build's ──
  eq('a form\'s cathode loading entered: an electrolyzer\'s (no default), not a fuel cell\'s',
     [G.sbLoadingEntered(FC), G.sbLoadingEntered(ELX), G.sbLoadingEntered(OLD), G.sbEnteredIn(ELX)('loading'),
      G.sbEnteredIn(FC)('loading'), G.sbEnteredIn(ELX)('cathode_layer'), G.sbEnteredIn(FC)('membrane')],
     [false, true, false, true, false, false, true]);
  const elxRuns = [entry('261221_EL5-A9', '2026-12-18T10:00:00Z', { values: { loading: 0.35 }, at: '2026-12-18T10:00:00Z',
                                                                    script: 'Electrolyzer Pol Curve' }),
                   entry('261221_BX7-S9', '2026-12-18T10:00:00Z', { values: { loading: 0.35 }, script: 'FC Durability' })];
  eq('a stored electrolyzer build of its cathode loading alone; a fuel cell\'s loading alone is none',
     [(G.sbStoredOf('261221_EL5-A9', elxRuns) || {}).values, G.sbStoredOf('261221_BX7-S9', elxRuns)], [{ loading: 0.35 }, null]);
  const elxLoad = G.sbSendParams({ anode_layer: 'PTL', cathode_layer: 'GDE', loading: '0.35' }, ELX, null, false);
  const fcLoad = G.sbSendParams({ anode_layer: 'GDL', cathode_layer: 'GDE', loading: '0.35' }, FC, null, false);
  eq('an electrolyzer\'s cathode loading alone keeps the cathode\'s layer; a fuel cell\'s doesn\'t',
     [['anode_layer' in elxLoad, 'cathode_layer' in elxLoad], ['anode_layer' in fcLoad, 'cathode_layer' in fcLoad]],
     [[false, true], [false, false]]);
  const changed = G.sbSendParams({ membrane: 'BM-15R', anode_layer: 'GDL', anode_type: '', cathode_layer: 'GDE',
                                   cathode_type: 'GDE-P40', loading: '0.4' }, FC, s2, true);
  eq('Change opened it: both layers sent, an emptied side\'s too, so the run records the whole build',
     [changed.anode_layer, changed.anode_type, changed.cathode_layer, changed.membrane], ['GDL', '', 'GDE', 'BM-15R']);
  eq('…its tape still not sent on a bare side', [G.sbSendParams({ cathode_layer: 'GDE', cathode_tape: 'CT-1' }, FC, null, true).cathode_tape],
     ['']);
  eq('the names a screen reader hears', [G.sbFieldName('anode', 'layer', 'GDL'), G.sbFieldName('cathode', 'type', 'GDE'),
     G.sbFieldName('anode', 'lot', 'PTE'), G.sbFieldName('cathode', 'tape_lot', 'GDL'), G.sbFieldName('anode', 'loading', '')],
     ['Anode layer', 'Cathode GDE type', 'Anode PTE lot', 'Cathode catalyst tape lot', 'Anode catalyst loading']);

  // ── who is asked ──
  const stored = new Set(['261221_BX7-S2', '261221_BX7-S1']);
  eq('a new sample with nothing of a build entered is asked',
     G.sbNeedingBuild([{ name: '261221_BX7-S3', params: { anode_layer: 'GDL', cathode_layer: 'GDE', loading: '0.4' } }],
                      FC, stored, new Set()), ['261221_BX7-S3']);
  eq('not one with a build entered, nor a stored one (built or not), nor one asked already, nor one unnamed',
     G.sbNeedingBuild([{ name: '261221_BX7-S3', params: { membrane: 'BM-15R' } }, { name: '261221_BX7-S2', params: {} },
                       { name: '261221_BX7-S1', params: {} }, { name: '261221_BX7-S9', params: {} }, { name: ' ', params: {} }],
                      FC, stored, new Set(['261221_BX7-S9'])), []);
  eq('a name twice is asked once', G.sbNeedingBuild([{ name: 'A', params: {} }, { name: ' A ', params: {} }], FC, stored, null), ['A']);
  eq('an entered anode loading is a build', G.sbNeedingBuild([{ name: 'A', params: { anode_loading: '0.1' } }], FC, stored, null), []);
  eq('a form without a build asks nothing', G.sbNeedingBuild([{ name: 'A', params: {} }], OLD, stored, null), []);
  eq('an electrolyzer\'s cathode loading alone is a build, a fuel cell\'s isn\'t',
     [G.sbNeedingBuild([{ name: 'A', params: { loading: '0.35' } }], ELX, stored, null),
      G.sbNeedingBuild([{ name: 'A', params: { loading: '0.35' } }], FC, stored, null)], [[], ['A']]);
  eq('the ask: one sample', G.sbAskText(['261221_EZ3-C3'], false),
     '261221_EZ3-C3 is not in the store yet, so there is no cell build to keep. Enter its build below, or run again to leave it blank.');
  eq('two sharing the form\'s', G.sbAskText(['A', 'B'], true),
     'A, B are not in the store yet, so there is no cell build to keep. Enter their build below, or run again to leave it blank.');
  eq('two with their own', G.sbAskText(['A', 'B'], false),
     'A, B are not in the store yet, so there is no cell build to keep. Enter their builds below, or run again to leave them blank.');

  // ── the ask beside the stand's ──
  const A = { name: 'A', stored: false }, Bb = { name: 'B', stored: true };
  eq('the stand alone, as it always read', G.standAskText([A], false, [], true, ''),
     'A is not in the store yet, so there is no stand to keep. Choose the stand it ran on. Auto-detect records only '
     + 'Scribner or FCTS, from the file types.');
  eq('a stored sample without a stand, as it always read', G.standAskText([Bb], false, [], false, ''),
     'B has no stand stored, so there is no stand to keep. Choose the stand it ran on.');
  eq('both kinds, shared, and the sample shown, as they always read', G.standAskText([A, Bb], true, undefined, false, 'A'),
     'A is not in the store yet and B has no stand stored, so there is no stand to keep. Choose the stand they ran on.'
     + ' With "All samples use same parameters?" ticked, the stand chosen here goes to every sample in this upload and '
     + 'replaces the stand of those already stored. To set it for the new ones only, untick it and choose the stand on '
     + 'each of them. The parameters shown are A\'s.');
  eq('the stand and the build of one new sample, as the mockup has it',
     G.standAskText([{ name: '261221_BX7-S3', stored: false }], false, ['261221_BX7-S3'], true, ''),
     '261221_BX7-S3 is not in the store yet, so there is no stand or cell build to keep. Choose the stand it ran on, '
     + 'and enter its build below or leave it blank. Auto-detect records only Scribner or FCTS, from the file types.');
  eq('of two sharing the form\'s', G.standAskText([A, { name: 'C', stored: false }], true, ['C', 'A'], false, ''),
     'A, C are not in the store yet, so there is no stand or cell build to keep. Choose the stand they ran on, and enter '
     + 'their build below or leave it blank. With "All samples use same parameters?" ticked, the stand chosen here goes '
     + 'to every sample in this upload and replaces the stand of those already stored. To set it for the new ones only, '
     + 'untick it and choose the stand on each of them.');
  eq('of two with their own', G.standAskText([A, { name: 'C', stored: false }], false, ['A', 'C'], false, 'A'),
     'A, C are not in the store yet, so there is no stand or cell build to keep. Choose the stand they ran on, and enter '
     + 'their builds below or leave them blank. The parameters shown are A\'s.');
  eq('different samples: the stand\'s, then the build\'s', G.standAskText([Bb], false, ['A'], true, ''),
     'B has no stand stored, so there is no stand to keep. Choose the stand it ran on. Auto-detect records only Scribner '
     + 'or FCTS, from the file types. A is not in the store yet, so there is no cell build to keep. Enter its build '
     + 'below, or run again to leave it blank.');
  eq('a stand for two, a build for one: apart', G.standAskText([A, { name: 'C', stored: false }], false, ['A'], false, ''),
     'A, C are not in the store yet, so there is no stand to keep. Choose the stand they ran on. A is not in the store '
     + 'yet, so there is no cell build to keep. Enter its build below, or run again to leave it blank.');
  eq('the build alone, with the sample shown', G.standAskText([], false, ['A'], true, 'A'),
     'A is not in the store yet, so there is no cell build to keep. Enter its build below, or run again to leave it '
     + 'blank. The parameters shown are A\'s.');

  // ── Multi-Sample's shared build ──
  const split = G.sbSharedSplit(['261221_BX7-S2', '261221_BX7-S3', '261221_BX7-S4', ' 261221_BX7-S3', ''], RUNS);
  eq('who takes it: the new samples (B-11); a stored one keeps its own, a build or none', split,
     { get: ['261221_BX7-S3'], keep: ['261221_BX7-S2', '261221_BX7-S4'] });
  eq('the line, as the mockup has it', G.sbSharedText(G.sbSharedSplit(['261221_BX7-S2', '261221_BX7-S3', '261221_BX7-S9'], RUNS)),
     'Goes to the 2 new samples in this upload, 261221_BX7-S3 and 261221_BX7-S9. 261221_BX7-S2 is stored and keeps its '
     + 'build.');
  eq('one new, two stored', G.sbSharedText({ get: ['C'], keep: ['A', 'B'] }),
     'Goes to C, the one new sample in this upload. A and B are stored and keep their builds.');
  eq('all new: nothing to say', [G.sbSharedText({ get: ['C'], keep: [] }), G.sbSharedText(null)], ['', '']);
  eq('all stored', G.sbSharedText(G.sbSharedSplit(['261221_BX7-S2', '261221_BX7-S1'], RUNS)),
     'Every sample in this upload is stored and keeps its build. To change one, untick “All samples use same '
     + 'parameters?” and choose Change on it.');

  // ── suggestions ──
  const b = (name, values) => entry(name, '2026-12-01T10:00:00Z', { values });
  const SUG = [
    b('S1', { membrane: 'BM-15R', membrane_lot: 'ML-2611-04', anode_layer: 'GDL', anode_type: 'GDL-C230', anode_tape: 'CT-Pt10-03', anode_tape_lot: 'CTL-2610-07' }),
    b('S2', { membrane: 'BM-15R', membrane_lot: 'ML-2611-04', anode_layer: 'GDE', anode_type: 'GDE-P40' }),
    b('S3', { membrane: 'BM-15R', membrane_lot: 'ML-2609-01', anode_type: 'GDL-B10' }),
    b('S4', { membrane: 'BM-12', membrane_lot: 'ML-2606-07', anode_tape: 'CT-Pt10-03', anode_tape_lot: 'CTL-2609-11' }),
    b('S4', { membrane: 'BM-12', membrane_lot: 'ML-2606-07' }),
    b('S5', { membrane: 'bm-15', membrane_lot: '' }),
    entry('S6', '2026-12-01T10:00:00Z'),
  ];
  eq('a type: each sample once, the most first, then by name', G.sbSuggest(SUG, 'membrane', '', {}),
     [{ value: 'BM-15R', n: 3 }, { value: 'BM-12', n: 1 }, { value: 'bm-15', n: 1 }]);
  eq('those containing what is typed, whatever the case', G.sbSuggest(SUG, 'membrane', 'bm-1', {}).map(x => x.value),
     ['BM-15R', 'BM-12', 'bm-15']);
  eq('…and only those', G.sbSuggest(SUG, 'membrane', '15R', {}).map(x => x.value), ['BM-15R']);
  eq('a lot: those stored with the type beside it', G.sbSuggest(SUG, 'membrane_lot', 'ML', { membrane: 'BM-15R' }),
     [{ value: 'ML-2611-04', n: 2 }, { value: 'ML-2609-01', n: 1 }]);
  eq('with no type beside it, every lot', G.sbSuggest(SUG, 'membrane_lot', '', { membrane: ' ' }).map(x => x.value),
     ['ML-2611-04', 'ML-2606-07', 'ML-2609-01']);
  eq('a tape\'s lot: those stored with that tape', G.sbSuggest(SUG, 'anode_tape_lot', '', { anode_tape: 'CT-Pt10-03' })
    .map(x => x.value), ['CTL-2609-11', 'CTL-2610-07']);
  eq('a type: those stored on the side\'s layer, and those stored without one',
     G.sbSuggest(SUG, 'anode_type', '', { anode_layer: 'GDL' }).map(x => x.value), ['GDL-B10', 'GDL-C230']);
  eq('on a GDE', G.sbSuggest(SUG, 'anode_type', '', { anode_layer: 'GDE' }).map(x => x.value), ['GDE-P40', 'GDL-B10']);
  const many = Array.from({ length: 9 }, (_, i) => b('M' + i, { membrane: 'BM-' + (i % 8) }));
  eq('six at most', G.sbSuggest(many, 'membrane', '', {}).length, 6);
  eq('none from nothing', [G.sbSuggest([], 'membrane', '', {}), G.sbSuggest(null, 'membrane', 'x', null)], [[], []]);

  // ── the table ──
  const fc = G.sbTableHtml(G.sbBuildFields(FC), 'fc');
  const ex = G.sbTableHtml(G.sbBuildFields(ELX), 'elx');
  const count = (s, x) => s.split(x).length - 1;
  eq('a fuel cell\'s: H₂ and air, the loading\'s unit in its row\'s name, no unit beside the boxes',
     [fc.includes('Anode<span class="sb-gas">H₂</span>'), fc.includes('Cathode<span class="sb-gas">air</span>'),
      fc.includes('<th scope="row">Catalyst Loading (mg Pt/cm²)</th>'), fc.includes('sb-unit')], [true, true, true, false]);
  eq('an electrolyzer\'s: O₂ and H₂, each unit beside its box',
     [ex.includes('Anode<span class="sb-gas">O₂</span>'), ex.includes('Cathode<span class="sb-gas">H₂</span>'),
      ex.includes('<th scope="row">Catalyst Loading</th>'), ex.includes('<span class="sb-unit">mg Ir/cm²</span>'),
      ex.includes('<span class="sb-unit">mg Pt/cm²</span>')], [true, true, true, true, true]);
  eq('the rows, in order', [...fc.matchAll(/<th scope="row">([^<]*)<\/th>/g)].map(m => m[1]),
     ['Layer', 'Type', 'Lot', 'Catalyst Tape', 'Catalyst Tape Lot', 'Catalyst Loading (mg Pt/cm²)']);
  eq('every side\'s field, once, by key', [...fc.matchAll(/data-param="([^"]*)"/g)].map(m => m[1]),
     ['anode_layer', 'cathode_layer', 'anode_type', 'cathode_type', 'anode_lot', 'cathode_lot', 'anode_tape',
      'cathode_tape', 'anode_tape_lot', 'cathode_tape_lot', 'anode_loading', 'loading']);
  eq('a layer: kept in a hidden field at its default, a button for each, each with its words',
     [fc.includes('<input type="hidden" id="param-anode_layer" data-param="anode_layer" value="GDL">')
      && fc.includes('<input type="hidden" id="param-cathode_layer" data-param="cathode_layer" value="GDE">'),
      count(fc, 'data-help="an.build.layer"'), ex.includes('value="PTL">'), ex.includes('data-v="PTE"')], [true, 4, true, true]);
  eq('a tape and its lot say so on a bare side', count(fc, '<div class="sb-none" hidden></div>'), 4);
  eq('the text fields: suggested, named for a screen reader', [count(fc, 'placeholder="Type or pick"'),
     count(fc, '<div class="sb-wrap">'), fc.includes('aria-label="Anode catalyst tape lot" data-list-label="Anode Catalyst Tape Lot"')],
     [8, 8, true]);
  eq('named as the mockup has them, a type and lot by their side\'s first layer until drawn',
     [...fc.matchAll(/aria-label="([^"]*)"/g)].map(m => m[1]),
     ['Anode layer', 'Cathode layer', 'Anode GDL type', 'Cathode GDE type', 'Anode GDL lot', 'Cathode GDE lot',
      'Anode catalyst tape', 'Cathode catalyst tape', 'Anode catalyst tape lot', 'Cathode catalyst tape lot',
      'Anode catalyst loading', 'Cathode catalyst loading']);
  eq('an electrolyzer anode\'s, by its PTL', ex.includes('aria-label="Anode PTL type"'), true);
  eq('the loading as the form had it: its default and its bounds',
     fc.includes('id="param-loading" data-param="loading" value="0.4" aria-label="Cathode catalyst loading" step="0.01" min="0.01" max="10"'),
     true);
  eq('an anode loading with no default starts empty', fc.includes('id="param-anode_loading" data-param="anode_loading" value=""'), true);
  eq('the membrane\'s fields: suggested in the grid, named', [G.paramFieldHtml(FC[4]).includes('<div class="sb-wrap"><input type="text" id="param-membrane"'),
     G.paramFieldHtml(FC[4]).includes('aria-label="Base Membrane"'), G.paramFieldHtml(FC[0]).includes('sb-wrap'),
     G.paramFieldHtml(FC[0]).includes('aria-label')], [true, true, false, false]);

  // ── the same table in Admin ──
  const adm = G.sbTableHtml(G.sbBuildFields(FC).map(f => f.key === 'loading' ? Object.assign({}, f, { readonly: true }) : f), 'fc', G.SB_ADMIN);
  const admElx = G.sbTableHtml(G.sbBuildFields(ELX), 'elx', G.SB_ADMIN);
  eq('no field of it is one a run collects (data-param), nor shares an id with the form\'s behind it',
     [adm.includes('data-param'), adm.includes('id="param-'), admElx.includes('data-param'), admElx.includes('id="param-')], [false, false, false, false]);
  eq('…every field, by its own name', [...adm.matchAll(/data-cb="([^"]*)"/g)].map(m => m[1]),
     ['anode_layer', 'cathode_layer', 'anode_type', 'cathode_type', 'anode_lot', 'cathode_lot', 'anode_tape', 'cathode_tape',
      'anode_tape_lot', 'cathode_tape_lot', 'anode_loading']);
  eq('the rows, the gases and the units are the form\'s', [[...adm.matchAll(/<th scope="row">([^<]*)<\/th>/g)].map(m => m[1]).join(),
     admElx.includes('Anode<span class="sb-gas">O₂</span>'), admElx.includes('<span class="sb-unit">mg Ir/cm²</span>')],
     [[...fc.matchAll(/<th scope="row">([^<]*)<\/th>/g)].map(m => m[1]).join(), true, true]);
  eq('no layer chosen, no default put in a box: only what is stored or chosen is shown',
     [adm, G.sbTableHtml(G.sbBuildFields(FC), 'fc', G.SB_ADMIN)].flatMap(h => [...h.matchAll(/ value="([^"]*)"/g)].map(m => m[1])).filter(Boolean), []);
  eq('its layer buttons are Admin\'s, with their own words', [count(adm, 'data-help="adm.build.layer"'), count(adm, 'admCbLayer('), adm.includes('an.build.layer'), adm.includes('sbSetLayer(')],
     [4, 4, false, false]);
  eq('a fuel cell\'s cathode loading is text, not a box', [adm.includes('<div class="adm-cb-ro" id="admcb-loading"'), adm.includes('data-cb="loading"'), admElx.includes('data-cb="loading"')],
     [true, false, true]);
  eq('each box can be emptied on all; the form\'s has no such button', [count(adm, 'data-help="adm.build.empty"'), fc.includes('adm.build.empty'), fc.includes('adm-cb-say')], [9, false, false]);

  // ── the fill's part ──
  const settings = { name: '261221_BX7-S2', fields: {
    geo_area: { status: 'run', value: 5 }, membrane: { status: 'run', value: 'BM-15R' }, anode_type: { status: 'run', value: 'X' },
    loading: { status: 'run', value: 0.2 }, ocv_threshold: { status: 'not_recorded' }, cathode_lot: { status: 'disagree', values: ['a', 'b'] } } };
  const plan = G.lkFillPlan(settings, FC, {});
  eq('a fill leaves the build to its section, but for the cathode\'s loading',
     [plan.filled, Object.keys(plan.set)], [['geo_area', 'loading'], ['geo_area', 'loading']]);
  eq('…and doesn\'t list its fields as not recorded, nor as disagreeing', [plan.notRecorded, plan.disagree], [['ocv_threshold'], []]);
  const plan2 = G.lkFillPlan({ fields: { loading: { status: 'not_recorded' } } }, FC, {});
  eq('a loading not recorded: left unsaid', [plan2.filled, plan2.notRecorded], [[], ['geo_area', 'ocv_threshold']]);
  const plan3 = G.lkFillPlan({ fields: { loading: { status: 'results', value: 0.3, analyses: ['ecsa'] } } }, FC, {});
  eq('a loading read from results: filled', plan3.set, { loading: '0.3' });
  const elxPlan = G.lkFillPlan({ fields: { geo_area: { status: 'run', value: 25 }, loading: { status: 'run', value: 0.3 }, eis_ref_voltage: { status: 'run', value: 1.25 } } }, ELX, {});
  eq('an electrolyzer\'s cathode loading comes with its build, not from a run before it', [elxPlan.filled, elxPlan.notRecorded],
     [['geo_area', 'eis_ref_voltage'], []]);
  const oldPlan = G.lkFillPlan({ fields: { loading: { status: 'not_recorded' } } }, OLD, {});
  eq('a form without a build: its loading said not recorded, as before', oldPlan.notRecorded, ['loading']);
  const ctx = { fields: FC, script: 'FC Durability', mode: 'sample', build: 'the cell build, below' };
  const filledLine = r => r.lines.find(l => l[0] === 'Filled')[1];
  eq('the box: the build one item, its loading in it', filledLine(G.lkBoxLines(settings, plan, ctx)),
     'Geometric area 5 cm² · the cell build, below');
  eq('the build alone', filledLine(G.lkBoxLines(settings, Object.assign({}, plan, { filled: ['loading'] }), ctx)),
     'the cell build, below');
  eq('nothing but the build', filledLine(G.lkBoxLines(settings, { set: {}, filled: [], notRecorded: [], disagree: [], skipped: [] }, ctx)),
     'the cell build, below');
  eq('no build: as before', filledLine(G.lkBoxLines(settings, plan, Object.assign({}, ctx, { build: '' }))),
     'Geometric area 5 cm² · Cathode catalyst loading 0.2 mg Pt/cm²');
  const fromResults = { fields: { geo_area: { status: 'results', value: 5, analyses: ['ecsa'] } } };
  eq('read from results, then the build', filledLine(G.lkBoxLines(fromResults, { set: { geo_area: '5' }, filled: ['geo_area'],
     notRecorded: [], disagree: [], skipped: [] }, Object.assign({}, ctx, { label: a => a.toUpperCase() }))),
     'Geometric area 5 cm², read from its ECSA results · the cell build, below');
  eq('the plan itself left as it was', plan.filled, ['geo_area', 'loading']);
  const none = G.lkBoxLines(settings, plan, Object.assign({}, ctx, { build: '', noBuild: true }));
  eq('a sample with no build stored: said so', none.lines.find(l => l[0] === 'Cell build'),
     ['Cell build', 'None stored for this sample, so the table is empty']);
  eq('…not said when it has one', G.lkBoxLines(settings, plan, ctx).lines.some(l => l[0] === 'Cell build'), false);
}

checks(PAGE);

// ── small breaks of the page that these checks must catch ──
const PAGE_MUTANTS = [
  ['Run sends an open table as it stood, whatever is stored since', "now ? sbFollowed(params, sbPutOver(put, read.at), now, fields, sbInSight(fields)).take : {}", '{}'],
  ['…or over what was typed', "now ? sbFollowed(params, sbPutOver(put, read.at), now, fields, sbInSight(fields)).take : {}", 'now ? sbTexts(now.values, fields) : {}'],
  ['…or another loading than the one in sight', "sbFollowed(params, sbPutOver(put, read.at), now, fields, sbInSight(fields)).take", "sbFollowed(params, sbPutOver(put, read.at), now, fields).take"],
  ['…the table told without it', 'build: sbRecorded(sent, fields)', 'build: sbRecorded(params, fields)'],
  ['…or with a tape that isn\'t sent', 'build: sbRecorded(sent, fields)', 'build: sbRecorded(as, fields)'],
  ['what a run empties not told', 'keys.filter(k => has(k) || emptied(k))', 'keys.filter(has)'],
  ['…of the whole build, with both layers', '.filter(part => whole || part.some(k => entered(k) && has(k)));', '.filter(part => part.some(k => entered(k) && has(k)));'],
  ['…of parts it gave nothing of', '.filter(part => whole || part.some(k => entered(k) && has(k)));', ';'],
  ['…a side taken for given by its layer or a fuel cell\'s loading', 'part.some(k => entered(k) && has(k))', 'part.some(has)'],
  ['…a fuel cell\'s loading with its cathode', "(whole || k !== 'loading' || entered(k)) && parts", 'parts'],
  ['…or never', "(whole || k !== 'loading' || entered(k)) && parts", "(k !== 'loading' || entered(k)) && parts"],
  ['a tape out of sight kept as its layer comes back from the store', "    if (layer in take && sbBare(texts[layer])) ['tape',", "    if (false) ['tape',"],
  ['…taken with any layer', 'if (layer in take && sbBare(texts[layer]))', 'if (layer in take)'],
  ['…taken with none', 'if (layer in take && sbBare(texts[layer]))', 'if (sbBare(texts[layer]))'],
  ['a row\'s Change sent under shared settings', 'const opened = !!open && !shared, now', 'const opened = !!open, now'],
  ['shared settings giving their build to a stored sample with none', " || (shared && stored.has(sbText(name)) ? { values: {} } : null);", ';'],
  ['…or keeping it from the new ones', "(shared && stored.has(sbText(name)) ? { values: {} } : null)", "(shared ? { values: {} } : null)"],
  ['…settings per sample keeping it from one with none', "(shared && stored.has(sbText(name)) ? { values: {} } : null)", "(stored.has(sbText(name)) ? { values: {} } : null)"],
  ['a loading stored since taken over the one in sight, folded', "  if (shown.values.loading !== undefined || now.values.loading === undefined) return now;\n", '  return now;\n'],
  ['what was changed by hand taken over', 'if (sbSame(f, texts[k], base[k]) && ', 'if ('],
  ['the table behind its own run, with it out', '(!put.seen || now[k] === put.seen[k] || coming', '(!put.seen || coming'],
  ['news judged against the table, not the store before', 'now[k] === put.seen[k] || coming', 'now[k] === texts[k] || coming'],
  ['an edit the run went out over, unread, taken for news', 'seen: now || null, base: run.texts,', 'seen: now || put.seen, base: run.texts,'],
  ['…known but for what Run left', 'seen: put.seen || !leave ? seen : null, base }', 'seen, base }'],
  ['…any store as unread', 'seen: now || null, base: run.texts,', 'seen: null, base: run.texts,'],
  ['the store before forgotten', '    seen[k] = now[k];\n', ''],
  ['what is taken not gone by after', '    base[k] = now[k];\n', ''],
  ['its own run, stored, taken for news', '|| coming.some(r => k in r.texts && sbSame(f, r.texts[k], now[k])));', ');'],
  ['…or only as it was written', 'k in r.texts && sbSame(f, r.texts[k], now[k])', 'r.texts[k] === now[k]'],
  ['…what it left as stored taken for empty', 'k in r.texts && sbSame(f, r.texts[k], now[k])', 'sbSame(f, r.texts[k], now[k])'],
  ['…or one before it', 'coming = put.past.concat(mine).filter(', 'coming = mine.filter('],
  ['…or one that was in the store before, for ever', 'filter(r => !r.over || (r.over.stored && r.over.at > put.asOf));', 'filter(r => !r.over || r.over.stored);'],
  ['…but not one heard stored since', 'filter(r => !r.over || (r.over.stored && r.over.at > put.asOf));', 'filter(r => !r.over);'],
  ['…which stay behind only the first', 'const past = put.out.length ? put.past : ', 'const past = put.out.length ? [] : '],
  ['…any sample\'s', 'filter(r => r.name === put.name)', 'filter(() => true)'],
  ['…or only one still out as this one went', 'filter(r => r.name === put.name)', 'filter(r => r.name === put.name && !r.over)'],
  ['…or one that was lost', '(r.over.stored && r.over.at > put.asOf)', '(r.over.at > put.asOf)'],
  ['a loading stored since taken over the one in sight', '    if (k === leave) return;\n', ''],
  ['…or news once the run is sent', 'seen: now || null, base: run.texts,', 'seen: now && put.seen, base: run.texts,'],
  ['an edit like its own run\'s missed for good', 'const own = mine.length > 0 && (', 'const own = ('],
  ['what is there already taken', ' && !sbSame(f, texts[k], now[k])) take[k] = now[k];', ') take[k] = now[k];'],
  ['what a run sent not gone by after', 'seen: now || null, base: run.texts, past,', 'seen: now || null, past,'],
  ['a run never over', '  if (kept >= 0) [out, past] = ', '  if (false) [out, past] = '],
  ['…or the first of two enough', '[kept < out.length - 1 ? out.slice(kept) : [], []]', '[[], []]'],
  ['…the ones before it still counted', 'out.slice(kept) : [], []]', 'out : [], []]'],
  ['…those from before the table too', '? out.slice(kept) : [], []];', '? out.slice(kept) : [], past];'],
  ['…it no longer', 'out.slice(kept) :', 'out.slice(kept + 1) :'],
  ['a run stored since a read began taken for in it', '!!o.run.over && o.run.over.at <= at)', '!!o.run.over)'],
  ['a run that failed taken for stored', 'out.findIndex(o => o.run.over && !o.run.over.stored)', 'out.findIndex(o => false)'],
  ['…or for out, in a read begun before', 'out.findIndex(o => o.run.over && !o', 'out.findIndex(o => o.run.over && o.run.over.at <= at && !o'],
  ['Run judging its read by the runs as they stand', 'sbPutOver(put, read.at), now,', 'sbPutOver(put, Infinity), now,'],
  ['what is being filled in kept as stored', 'opened || (!!filling && !shared))', 'opened)'],
  ['…with shared settings too', 'opened || (!!filling && !shared))', 'opened || !!filling)'],
  ['…what it sent not by hand again', '    if (i === out.length) { seen = was.seen || seen; base = back(base); }\n', ''],
  ['…by hand with one after it out', '    if (i === out.length) { seen = was.seen || seen; base = back(base); }', '    { seen = was.seen || seen; base = back(base); }'],
  ['…taking what came since with it', 'v === sent[k] ? was.base[k] : v', 'was.base[k]'],
  ['…the one after it still going by it', '(n === i ? { run: o.run, seen: o.seen || was.seen, base: back(o.base) } : o)', 'o'],
  ['…or what it had for one before it, unread, forgotten', 'seen = was.seen || seen;', 'seen = was.seen;'],
  ['…what the store had for it kept as known', 'if (i === out.length) { seen = was.seen || seen; base', 'if (i === out.length) { base'],
  ['two lots of one number the same', "x === y || (f.type === 'number' && x", "x === y || (x"],
  ['Run not reading the store for an open build', 'if (askStand || askBuild || anyOpen) {', 'if (askStand || askBuild) {'],
  ['the cathode\'s loading given a key of its own', "function sbKey(side, row) { return side === 'cathode' && row === 'loading' ? 'loading' : `${side}_${row}`; }",
   'function sbKey(side, row) { return `${side}_${row}`; }'],
  ['a layer taken for a build', "function sbEntered(key) { return !/_layer$/.test(String(key)) && key !== 'loading'; }",
   "function sbEntered(key) { return key !== 'loading'; }"],
  ['a loading taken for a build', "function sbEntered(key) { return !/_layer$/.test(String(key)) && key !== 'loading'; }",
   'function sbEntered(key) { return !/_layer$/.test(String(key)); }'],
  ['a PTE given a tape', "const SB_BARE = ['GDE', 'PTE'];", "const SB_BARE = ['GDE'];"],
  ['the oldest of two entries', "    if (r && sbText(r.sample_name) === n && (!best || String(r.timestamp || '') > String(best.timestamp || ''))) best = r;",
   "    if (r && sbText(r.sample_name) === n && !best) best = r;"],
  ['a build that is only layers', '  if (!Object.keys(values).some(sbEntered) && !loading) return null;', ''],
  ['empty values kept', "  Object.entries(b.values).forEach(([k, v]) => { if (sbText(v) !== '') values[k] = v; });",
   '  Object.entries(b.values).forEach(([k, v]) => { values[k] = v; });'],
  ['a bare side\'s tape in its line', '    if (!sbBare(layer)) {\n      const tape = t(k(\'tape\')), lot = t(k(\'tape_lot\'));',
   '    if (true) {\n      const tape = t(k(\'tape\')), lot = t(k(\'tape_lot\'));'],
  ['the tape\'s lot left out', "      parts.push(tape ? `tape ${tape}${lot ? `, lot ${lot}` : ''}` : (lot ? `tape lot ${lot}` : ''));",
   "      parts.push(tape ? `tape ${tape}` : '');"],
  ['the date left out', "  return `from its ${s.script ? (label ? label(s.script) : s.script) + ' ' : ''}run${day ? ' of ' + day : ''}`;",
   "  return `from its ${s.script ? (label ? label(s.script) : s.script) + ' ' : ''}run`;"],
  ['a kept build sent as the form had it', '  if (stored && !open) {\n    const loading = !sbLoadingEntered(fields);',
   '  if (false) {\n    const loading = !sbLoadingEntered(fields);'],
  ['a fuel cell\'s loading emptied for a kept build', "      if (k !== 'loading' || !loading) out[k] = '';", "      out[k] = '';"],
  ['the stored loading not sent', "      else if (stored.values[k] !== undefined) out[k] = String(stored.values[k]);", ''],
  ['an electrolyzer\'s loading sent for a kept build', '    const loading = !sbLoadingEntered(fields);', '    const loading = true;'],
  ['a kept build sent', "      if (k !== 'loading' || !loading) out[k] = '';", "      if (k === 'loading' && loading) out[k] = '';"],
  ['a bare side\'s tape sent', "    if (sbBare(out[layer])) {\n      out[sbKey(side, 'tape')] = '';",
   "    if (false) {\n      out[sbKey(side, 'tape')] = '';"],
  ['an opened build kept', '  if (open) return null;\n  const shown = sbStoredOf(name, shownRuns);', '  const shown = sbStoredOf(name, shownRuns);'],
  ['a build kept that the form didn\'t show', '  if (!shown) return null;\n  const now = (freshRuns && sbStoredOf(name, freshRuns)) || shown;\n  if (shown.values', '  const now = (freshRuns && sbStoredOf(name, freshRuns)) || shown;\n  if (!now) return null;\n  if (!shown || shown.values'],
  ['the build shown kept, not the store\'s now', '  const now = (freshRuns && sbStoredOf(name, freshRuns)) || shown;\n', '  const now = shown;\n'],
  ['the table sent when the store has none now', '  const now = (freshRuns && sbStoredOf(name, freshRuns)) || shown;\n', '  const now = freshRuns ? sbStoredOf(name, freshRuns) : shown;\n  if (!now) return null;\n'],
  ['a fuel cell\'s loading taken for a build', "  return !!f && sbText(f.default) === '';", '  return !!f;'],
  ['an electrolyzer\'s loading not taken for one', "  return key => sbEntered(key) || (loading && key === 'loading');",
   '  return key => sbEntered(key);'],
  ['a stored loading alone never a build', '  if (!Object.keys(values).some(sbEntered) && !loading) return null;',
   '  if (!Object.keys(values).some(sbEntered)) return null;'],
  ['a layer dropped for a build Change opened', '    if (open) return;\n    const own', '    const own'],
  ['a type named without its layer', "  if (row === 'type' || row === 'lot') return `${s} ${layer ? layer + ' ' : ''}${row}`;",
   "  if (row === 'type' || row === 'lot') return `${s} ${row}`;"],
  ['stored samples without a build given the shared one', "  const stored = new Set((runs || []).map(r => sbText(r && r.sample_name)));",
   "  const stored = new Set((runs || []).filter(r => r && r.build).map(r => sbText(r && r.sample_name)));"],
  ['a sample with no build not said', "  if (c.noBuild) out.lines.push(['Cell build', 'None stored for this sample, so the table is empty']);", ''],
  ['an empty side\'s layer sent', "    if (!own.some(k => sbText(out[k]) !== '')) delete out[layer];", ''],
  ['a stored sample asked', '    if ((stored && stored.has(n)) || (asked && asked.has(n))) return;', '    if (asked && asked.has(n)) return;'],
  ['asked again', '    if ((stored && stored.has(n)) || (asked && asked.has(n))) return;', '    if (stored && stored.has(n)) return;'],
  ['several sharing the form asked for builds', "    + `Enter ${one ? 'its build' : shared ? 'their build' : 'their builds'} below, or run again to leave `",
   "    + `Enter ${one ? 'its build' : 'their builds'} below, or run again to leave `"],
  ['asked together for different samples', '  const together = needing.length && !bare.length && fresh.length === nb.length && fresh.every(e => nb.includes(e.name));',
   '  const together = needing.length && nb.length;'],
  ['the build\'s ask dropped beside a stand\'s', "  if (nb.length && !together) text = (text ? text + ' ' : '') + sbAskText(nb, shared);", ''],
  ['Auto-detect said for a build alone', '  if (needing.length && autoDetect) {', '  if (autoDetect) {'],
  ['a stored build given the shared one', '    (stored.has(n) ? keep : get).push(n);', '    get.push(n);'],
  ['one and many swapped', "  return `${to} ${lkAnd(keep)} ${keep.length === 1 ? 'is stored and keeps its build' : 'are stored and keep their builds'}.`;",
   "  return `${to} ${lkAnd(keep)} ${keep.length !== 1 ? 'is stored and keeps its build' : 'are stored and keep their builds'}.`;"],
  ['a lot not by its type', '    if (SB_LOT_OF[key] && by && sbText(v[SB_LOT_OF[key]]) !== by) return;', ''],
  ['a sample counted twice', '    if (!name || seen.has(name) || !v || typeof v !== \'object\') return;', "    if (!name || !v || typeof v !== 'object') return;"],
  ['not the most first', '    .sort((a, b) => b.n - a.n || a.value.localeCompare(b.value))', '    .sort((a, b) => a.value.localeCompare(b.value))'],
  ['what is typed ignored', '    .filter(x => !q || x.value.toLowerCase().includes(q))', '    .filter(x => true)'],
  ['a type without a stored layer left out', "    if (SB_LAYER_OF[key] && layer && sbText(v[SB_LAYER_OF[key]]) && sbText(v[SB_LAYER_OF[key]]) !== layer) return;",
   "    if (SB_LAYER_OF[key] && layer && sbText(v[SB_LAYER_OF[key]]) !== layer) return;"],
  ['the unit in the row\'s name for two metals', "    const name = row === 'loading' && one && units.anode ? `${label} (${units.anode})` : label;",
   "    const name = row === 'loading' ? `${label} (${units.anode})` : label;"],
  ['the build filled from runs', "    if (f.group === 'build' && (key !== 'loading' || sbText(f.default) === '' || (g.status !== 'run' && g.status !== 'results'))) return;",
   "    if (f.group === 'build' && key === 'nothing') return;"],
  ['the build said not recorded', "    if (f.group === 'build' && (key !== 'loading' || sbText(f.default) === '' || (g.status !== 'run' && g.status !== 'results'))) return;",
   "    if (f.group === 'build' && key !== 'loading' && (g.status === 'run' || g.status === 'results')) return;"],
  ['an electrolyzer\'s loading filled from its runs', "key !== 'loading' || sbText(f.default) === '' || (g.status", "key !== 'loading' || (g.status"],
  ['an Admin edit called a run', "  if (s.admin) return `from an Admin edit${day ? ' of ' + day : ''}`;\n", ''],
  ['an electrolyzer\'s loading set in Admin taken for none', '    && (!!b.admin || (typeof lkFormFields', '    && ((typeof lkFormFields'],
  ['the Admin table\'s fields collected by a run', "const SB_ADMIN = { id: 'admcb-', data: 'cb',", "const SB_ADMIN = { id: 'admcb-', data: 'param',"],
  ['the Admin table sharing the form\'s ids', "const SB_ADMIN = { id: 'admcb-',", "const SB_ADMIN = { id: 'param-',"],
  ['a layer chosen for the admin', "return f && at !== SB_ADMIN ? ", "return f ? "],
  ['a default put in Admin\'s box', "`value=\"${admin || f.default === undefined ? '' : f.default}\"`", "`value=\"${f.default === undefined ? '' : f.default}\"`"],
  ['a fuel cell\'s loading editable in Admin', "  if (f.readonly) return ", "  if (false) return "],
  ['Admin\'s layers changing the form\'s', "onclick=\"${admin ? 'admCbLayer' : 'sbSetLayer'}(", "onclick=\"${'sbSetLayer'}("],
  ['the loading beside the build', "  if (c.build) plan = Object.assign({}, plan, { filled: plan.filled.filter(k => k !== 'loading') });", ''],
  ['the build left out of the box', '  if (c.build) out.lines[0][1] = plan.filled.length ? `${out.lines[0][1]} · ${c.build}` : c.build;', ''],
];
quiet = true;
for (const [lbl, a, b] of PAGE_MUTANTS) {
  const n = PAGE.split(a).length - 1;
  if (n !== 1) { quiet = false; eq('page mutant anchor found once: ' + lbl, n, 1); quiet = true; continue; }
  failed = false;
  try { checks(PAGE.replace(a, () => b)); } catch (e) { failed = true; }   // a mutant that throws is caught too
  quiet = false;
  eq('page mutant caught: ' + lbl, failed, true);
  quiet = true;
}
quiet = false;
console.log(`${pass} passed, ${fail} failed`);
if (fail) process.exitCode = 1;
