/* Offline harness for the cell build on the Analysis form (app/templates/index.html; December 2026): the page's own
   functions, taken from its source and run headless. A stored sample's build from the index entries (sbStoredOf) and
   its folded line (sbSummaryLines, sbFromText); what a run sends of the build (sbSendParams); which new samples are
   asked for theirs, and what the ask says beside the stand's (sbNeedingBuild, sbAskText, standAskText); who takes
   Multi-Sample's shared build (sbSharedSplit, sbSharedText); what each field suggests (sbSuggest); the table
   (sbTableHtml) and the fill's part in it (lkFillPlan, lkBoxLines). Then small breaks of them that these checks must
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

const CONSTS = ['SB_ROWS', 'SB_SIDES', 'SB_GAS', 'SB_BARE', 'SB_LOT_OF', 'SB_LAYER_OF', 'SB_MAX', 'LK_MONTHS', 'LK_NEVER',
                'LK_DURABILITY'];
const FNS = ['sbKey', 'sbBuildFields', 'sbEntered', 'sbLoadingEntered', 'sbEnteredIn', 'sbFieldName', 'lkFormFields', 'sbBare', 'sbText', 'sbUnits', 'sbStoredOf', 'sbSummaryLines',
             'sbFromText', 'sbSendParams', 'sbKeptOf', 'sbNeedingBuild', 'sbAskText', 'sbSharedSplit', 'sbSharedText', 'sbSuggest',
             'sbSuggestWrap', 'sbTableHtml', 'sbCellHtml', 'standAskText', 'paramFieldHtml', 'runKey', 'lkFieldWords',
             'lkValueText', 'lkAnd', 'lkDay', 'lkDate', 'lkPerson', 'lkResultsWord', 'lkFillPlan', 'lkBoxLines'];

function load(page) {
  // The page's own esc (a div's textContent read back as markup) escapes &, < and > only.
  const src = 'function esc(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }\n'
    + 'var scriptDefs = this.defs;\n'
    + CONSTS.map(n => constSrc(page, n)).join('\n') + '\n' + FNS.map(n => fnSrc(page, n)).join('\n') + '\n'
    + `this.out = { ${FNS.join(', ')}, SB_ROWS };`;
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
  ['a build kept that the form didn\'t show', '  if (!shown) return null;\n  return (freshRuns', '  return (freshRuns'],
  ['the build shown kept, not the store\'s now', '  return (freshRuns && sbStoredOf(name, freshRuns)) || shown;', '  return shown;'],
  ['the table sent when the store has none now', '  return (freshRuns && sbStoredOf(name, freshRuns)) || shown;',
   '  return freshRuns ? sbStoredOf(name, freshRuns) : shown;'],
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
  ['the build filled from runs', "    if (f.group === 'build' && (key !== 'loading' || (g.status !== 'run' && g.status !== 'results'))) return;",
   "    if (f.group === 'build' && key === 'nothing') return;"],
  ['the build said not recorded', "    if (f.group === 'build' && (key !== 'loading' || (g.status !== 'run' && g.status !== 'results'))) return;",
   "    if (f.group === 'build' && key !== 'loading' && (g.status === 'run' || g.status === 'results')) return;"],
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
