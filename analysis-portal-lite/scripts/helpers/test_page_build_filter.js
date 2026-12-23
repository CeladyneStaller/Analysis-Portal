/* Offline harness for Cell build, the filter Recall and Comparisons share (app/templates/index.html; December 2026): what
   a sample has for each field (bfValue), a loading's range (bfRange), whether it passes (bfPasses), the values to tick
   with their counts (bfOptions) and what the search finds (bfFind), how it all reads; then the control and its list drawn on a small fake page
   (page_dom.js) from the page's own markup, and used: Recall's table (applyViewFilters), Comparisons' Add curves
   (cmpRenderPick) and the custom plot's list (cpRenderPick), each run as the page has it over stand-ins for what they
   draw with. Then small breaks of them that these checks must catch. Every name and number is invented.

   Run:  node scripts/helpers/test_page_build_filter.js */
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { El } = require('./page_dom.js');

const PAGE = fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'templates', 'index.html'), 'utf8');

let pass = 0, fail = 0, quiet = false, failed = false;
function eq(label, got, want) {
  const g = JSON.stringify(got), w = JSON.stringify(want);
  if (g === w) { if (!quiet) pass++; return; }
  failed = true;
  if (!quiet) { fail++; console.log('  FAIL ' + label + '\n       got:  ' + g + '\n       want: ' + w); }
}
const ok = (label, cond) => eq(label, !!cond, true);

function fnSrc(page, name) {
  const i = page.search(new RegExp(`\\n(async )?function ${name}\\(`));
  if (i < 0) throw new Error('no function ' + name);
  let depth = 0, j = page.indexOf('{', page.indexOf(')', i));
  for (; j < page.length; j++) {
    if (page[j] === '{') depth++;
    else if (page[j] === '}' && --depth === 0) break;
  }
  return page.slice(i + 1, j + 1);
}
function constSrc(page, name) {
  const m = page.match(new RegExp(`\\nconst ${name} = [\\s\\S]*?;(?=\\s*(?://.*)?\\n)`));
  if (!m) throw new Error('no const ' + name);
  return m[0];
}
// A control and its list, as the page's markup has them.
function anchorOf(page, id) {
  const at = page.indexOf(`id="${id}"`), from = page.lastIndexOf('<span class="vf-anchor"', at), pop = page.indexOf('<div class="vf-pop bf-pop"', at);
  if (at < 0 || from < 0 || pop < 0) throw new Error('no control ' + id);
  return page.slice(from, page.indexOf('</span>', pop) + 7);
}

const CONSTS = ['FILTER_FIELDS', 'SB_SIDES', 'SB_BARE', 'inFamily', 'BF_ROWS', 'BF_KEYS', 'BF_TABS', 'BF_AT', 'BF_RANGE', 'cpIsTest', 'cpCounts', 'cpId', 'cpOn', 'ownWhen'];
const FNS = ['escapeHtml', 'escapeAttr', 'lkValueText', 'lkAnd', 'lkSome', 'lkPerson', 'lkBy', 'lkClaims', 'lkClaimable', 'sbKey', 'sbBare', 'sbText', 'runKey',
             'bfName', 'bfValue', 'bfRange', 'bfRangeEnd', 'bfRanged', 'bfListed', 'bfText', 'bfPasses', 'bfOrder', 'bfCounts', 'bfOpts', 'bfOptions',
             'bfFindsLoading', 'bfFind', 'bfRead', 'bfTicked', 'bfChips', 'bfControlText', 'bfCellText', 'bfPopHtml', 'bfOptHtml',
             'bfSync', 'bfDraw', 'bfToggle', 'bfPlace', 'bfKey', 'bfPick', 'bfSearch', 'bfTick', 'bfClear', 'bfRedraw',
             'vfTogglePop', 'ownKeys', 'ownPasses', 'ownText', 'ownCell', 'ownCellHtml', 'ownSortRows', 'ownCompare', 'ownKeyOpen', 'cmpSortHow',
             'clearFilter', 'clearAllFilters', 'renderFilterChips', 'applyViewFilters', 'standFamily', 'familyFilter', 'standMatches',
             'cmpClearFilter', 'cmpClearFilters', 'cmpRenderPick', 'cpRenderPick', 'grpChip'];

// ── invented samples ──
const ALEX = 'alex.kim@example.com', DANA = 'dana.ortiz@example.com';
const A1 = { anode_layer: 'GDL', anode_type: 'GDL-C230', anode_lot: 'GL-12', anode_tape: 'CT-03', anode_tape_lot: 'CTL-07', anode_loading: 0.1 };
const A2 = { anode_layer: 'GDL', anode_type: 'GDL-H14', anode_lot: 'GL-9', anode_tape: 'CT-03', anode_loading: 0.05 };       // its tape's lot not recorded
const C1 = { cathode_layer: 'GDE', cathode_type: 'GDE-P40', cathode_lot: 'GE-03', loading: 0.4 };
const C2 = { cathode_layer: 'GDL', cathode_type: 'GDL-C230', cathode_lot: 'GL-11', cathode_tape: 'CT-41', cathode_tape_lot: 'CTL-02', loading: 0.25 };
const E1 = { anode_layer: 'PTE', anode_type: 'PTE-Ir20', anode_loading: 2 };
const run = (name, fam, values, more) => Object.assign({ bin_id: 'K-' + name, sample_name: name, timestamp: '2026-12-1' + name.slice(-1) + 'T10:00:00Z', stand: 'FCTS 2', fam,
  script: fam === 'fc' ? 'Fuel Cell Full Analysis' : 'Electrolyzer Pol Curve', by: [ALEX], Data: [{ Analysis: fam === 'fc' ? 'polcurve' : 'elx_polcurve', step: 'b5' }] },
  values ? { build: { at: '2026-12-18T10:00:00Z', script: 'FC Durability', values } } : {}, more || {});
const S1 = run('BX7-S1', 'fc', Object.assign({ membrane: 'BM-15R', membrane_lot: 'ML-02' }, A1, C2));
const S2 = run('BX7-S2', 'fc', Object.assign({ membrane: 'BM-15R', membrane_lot: 'ML-04' }, A1, C1), { by: [DANA] });
const S3 = run('BX6-S3', 'fc', Object.assign({ membrane: 'BM-12', membrane_lot: 'ML-10' }, A2, C1), { stand: 'FCTS 3' });
const S4 = run('BX6-S4', 'fc', null);
const S5 = run('BX6-S5', 'fc', { membrane: 'BM-9', loading: 0.4 }, { stand: 'FCTS 3', by: [], claims: [] });
const E6 = run('EL5-A6', 'elx', Object.assign({ membrane: 'BM-50E' }, E1, C1));
const RUNS = [S1, S2, S3, S4, S5, E6];
const names = rows => rows.map(r => r.sample_name);
const map = o => new Map(Object.entries(o).map(([k, v]) => [k, new Set(v)]));

let SOURCE = [null, ''];
function load(page, me) {
  if (SOURCE[0] !== page) SOURCE = [page, CONSTS.map(n => constSrc(page, n)).join('\n') + '\n' + FNS.map(n => fnSrc(page, n)).join('\n')];
  const doc = { activeElement: null, documentElement: { clientWidth: 1200 }, scrolled: [] };
  const E = (tag, attrs, kids) => { const e = new El(doc, tag, attrs); (kids || []).forEach(k => e.appendChild(k)); return e; };
  doc.root = E('html'); doc.body = E('body'); doc.root.appendChild(doc.body);
  doc.createElement = t => new El(doc, t);
  doc.getElementById = id => doc.root.querySelector('#' + id);
  doc.querySelector = s => doc.root.querySelector(s);
  doc.querySelectorAll = s => doc.root.querySelectorAll(s);
  const recall = E('div', { id: 'view-view', class: 'tabview' }), compare = E('div', { id: 'view-compare', class: 'tabview' });
  recall.innerHTML = anchorOf(page, 'vf-build-wrap') + '<div class="vf-pop" id="vfByPop"></div>'
    + ['vf-sample', 'vf-script', 'vf-stand', 'vf-since', 'vf-until'].map(x => `<input id="${x}">`).join('')
    + ['vf-script-wrap', 'vf-stand-wrap', 'vf-dates-wrap', 'viewCount', 'viewMeta', 'vfChips'].map(x => `<span id="${x}"></span>`).join('')
    + '<div id="vfFamily"><button class="vf-fam" data-fam="fc"><span class="vf-famn"></span></button><button class="vf-fam" data-fam="elx"><span class="vf-famn"></span></button><button class="vf-fam" data-fam=""><span class="vf-famn"></span></button></div>';
  compare.innerHTML = anchorOf(page, 'cfw-build') + '<div class="vf-pop" id="cfByPop"></div><div class="cmp-pickhead"><span class="cmp-t"></span></div><input id="cf-q">'
    + ['cfw-stand', 'cfw-has', 'cfw-step', 'cmpFChips', 'cmpPickHint', 'cmpStatBtns', 'cmpNote', 'cpPickCtl', 'cf-step', 'cf-has'].map(x => `<div id="${x}"></div>`).join('') + '<div id="cmpPick"></div>';
  doc.body.appendChild(recall); doc.body.appendChild(compare);
  const src = SOURCE[1] + `
    var LK_ME = this.me, _viewPeople = { '${ALEX}': 'Alex Kim', '${DANA}': 'Dana Ortiz' }, _viewRuns = [], _lastViewRows = null, _vfRows = null;
    var VF_BY = new Set(), VF_BUILD = new Map(), VF_CLAIM = false, VF_ANALYSES = new Set(), VF_COLS = null, VF_COND = {}, VF_STEP_POP_FOR = null, VF_FAMILY = '', _vfBothFamilies = true;
    var CF = { stand: '', step: '', cond: '', has: '', by: new Set(), build: new Map(), sort: '' }, CF_COND = {}, LOG = {};
    const runFamilies = r => new Set([r.fam]), allRunAnalyses = r => (r.Data || []).map(d => d.Analysis), anaFamily = a => (/^elx/.test(a) ? 'elx' : 'fc');
    const vfFamily = () => VF_FAMILY, anaLabel = a => a, scriptDisplayName = s => s, vfCondCount = () => ({ chosen: 1, total: 2 });
    function vfOwnSync() {} function vfRenderControls(rows) {} function vfSyncStepPop() {} function populateMetricPicker() {} function updateTrend() {}
    function renderViewRuns(rows) { LOG.rows = rows; }
    function vfRenderBy(all, rows) { LOG.by = [all, rows]; }
    // Comparisons
    var CMP_TYPE = 'polcurve', CP_TYPE = 'custom', CMP_SEL = new Map(), CMP_PICKING = false, CMP_PICKED = new Set(), CP_ACT = { pick: [] }, CP_OPENED = '', CP_SAVED = '', GRP_NOW = null;
    const cmpUnitWord = () => 'step', cmpNoStats = () => false, cmpActHold = () => true, cmpAliasOf = () => '', cmpCondAna = t => t, cmpCondKey = () => CMP_TYPE, cmpCurveId = (k, s) => k + '|' + s;
    const vfFacetsFor = () => [], cmpUnitPasses = () => true, cmpUnitsFor = (r, t) => (r.Data || []).filter(d => d.Analysis === t).map(d => ({ step: d.step, cond: '' }));
    function cmpSamples() { return _viewRuns.filter(r => cmpUnitsFor(r, CMP_TYPE).length); }
    function cmpShownUnits(r) { return cmpUnitsFor(r, CMP_TYPE); }
    function cmpFillStands() {} function cmpSyncCondPop() {} function cmpStepVocab() { return []; } function pickGrip() { return ''; } function nameColApply() {}
    function cmpSyncBy(all, rows) { LOG.cby = [all, rows]; }
    const sdInfoHtml = () => '', sdLineHtml = () => '';       // the build under each name, test_page_details.js's
    // the custom plot: one quantity, V @ 1 A/cm², on its left axis
    var X = { key: 'j', fam: 'perf', unit: 'A/cm²' }, CP = { assign: { perf: { v1: { side: 'L', ord: 0, shape: 0 } }, dur: { v1: { side: 'L', ord: 0, shape: 0 } } }, curves: {}, has: 'any' };
    const CP_Q = { perf: [{ id: 'v1', name: 'V @ 1 A/cm²' }], dur: [{ id: 'v1', name: 'V @ 1 A/cm²' }] }, CP_SHAPES = ['o'];
    const cpX = () => X, cpColours = () => new Map(), cpSeriesVocab = () => [], cpFamHas = r => r.fam === 'fc', cpStepVocab = () => [], cpCondFacets = () => [], cpSamplesOf = () => [];
    const cpSeriesPasses = () => true, cpKey = () => '', cpDashOf = () => '', cpBare = () => true, cpLife = () => '', cmpCondCount = () => ({ set: false });
    const cpSeriesOf = r => ({ list: r.nov1 ? [] : [{ sid: 'b5', label: 'b5', match: 'b5' }], loading: false, failed: false });
    this.out = { ${FNS.join(', ')}, BF_AT, BF_TABS, BF_KEYS, log: () => LOG,
      get: k => ({ VF_BUILD, CF, VF_BY, LOG })[k],
      set: o => { if ('runs' in o) _viewRuns = o.runs; if ('build' in o) VF_BUILD = o.build; if ('by' in o) VF_BY = o.by; if ('claim' in o) VF_CLAIM = o.claim; if ('fam' in o) VF_FAMILY = o.fam;
                  if ('cf' in o) Object.assign(CF, o.cf); if ('type' in o) CMP_TYPE = o.type; if ('x' in o) X = Object.assign({}, X, o.x); if ('has' in o) CP.has = o.has; if ('ana' in o) VF_ANALYSES = o.ana; } };`;
  const ctx = { document: doc, me, window: { scrollX: 0, scrollY: 0 } };
  vm.runInNewContext(src, ctx);
  const G = ctx.out;
  G.doc = doc; G.win = ctx.window;
  G.el = id => doc.getElementById(id);
  return G;
}

const plain = el => el.textContent.replace(/\s+/g, ' ').trim();
// The list as it reads: [value, count, ticked], a heading before each field's.
const listed = pop => pop.querySelector('.vf-popbody').children.map(c => c.classList.contains('vf-grp') ? '# ' + plain(c)
  : c.classList.contains('bf-none') ? '! ' + plain(c)
  : [plain(c.querySelector('.bf-l')), Number(plain(c.querySelector('.vf-unit')))].concat(c.querySelector('input').checked ? ['on'] : []));
const cellOf = (pop, key) => pop.querySelectorAll('.bf-cell').filter(b => b.dataset.bf === key)[0];

function checks(page) {
  let G = load(page, { email: ALEX, name: 'Alex Kim' });

  // ── the fields, and what a sample has for one ──
  eq('the table\'s fields, its cathode\'s loading under its old key', G.BF_KEYS, ['membrane', 'membrane_lot', 'anode_layer', 'anode_type', 'anode_lot', 'anode_tape', 'anode_tape_lot',
     'anode_loading', 'cathode_layer', 'cathode_type', 'cathode_lot', 'cathode_tape', 'cathode_tape_lot', 'loading']);
  eq('their names', ['membrane', 'membrane_lot', 'anode_tape_lot', 'anode_loading', 'cathode_type', 'loading'].map(k => G.bfName(k)),
     ['membrane', 'membrane lot', 'anode tape lot', 'anode loading', 'cathode type', 'cathode loading']);
  eq('a sample\'s values, a loading as a number reads', ['membrane', 'anode_lot', 'anode_loading', 'loading'].map(k => G.bfValue(S1, k)), ['BM-15R', 'GL-12', '0.1', '0.25']);
  eq('…stored as text, or with a float\'s tail, the same', [G.bfValue({ build: { values: { loading: '0.40' } } }, 'loading'), G.bfValue({ build: { values: { loading: 0.1 + 0.2 } } }, 'loading')], ['0.4', '0.3']);
  eq('…on the anode too', G.bfValue({ build: { values: { anode_loading: '0.40' } } }, 'anode_loading'), '0.4');
  eq('…a text that isn\'t a number, as it is', G.bfValue({ build: { values: { loading: 'low' } } }, 'loading'), 'low');
  eq('…a type or lot that reads as a number is left as typed', G.bfValue({ build: { values: { anode_lot: ' 0040 ' } } }, 'anode_lot'), '0040');
  eq('no tape on a GDE or a PTE: which', [G.bfValue(S2, 'cathode_tape'), G.bfValue(S2, 'cathode_tape_lot'), G.bfValue(E6, 'anode_tape')], [' GDE', ' GDE', ' PTE']);
  eq('…on a GDL, not recorded', [G.bfValue(S3, 'anode_tape_lot'), G.bfValue(S5, 'cathode_tape'), G.bfValue(S5, 'anode_layer')], ['', '', '']);
  eq('…and so is anything else a GDE has none of', G.bfValue({ build: { values: { cathode_layer: 'GDE', cathode_type: 'GDE-P40' } } }, 'cathode_lot'), '');
  eq('no build stored: nothing for any field', [S4, {}, null, { build: null }, { build: { values: null } }].map(r => G.bfValue(r, 'membrane')), ['', '', '', '', '']);
  eq('how one reads in the list', [G.bfText('anode_type', 'GDL-C230'), G.bfText('loading', '0.40'), G.bfText('anode_loading', '1.95'), G.bfText('loading', 'low'), G.bfText('anode_tape', ' PTE'), G.bfText('membrane', '')],
     ['GDL-C230', '0.40–0.45 mg/cm²', '1.95–2.00 mg/cm²', 'low', 'None with a PTE', 'Not recorded']);

  // ── a loading, by its range ──
  const loaded = v => run('BX8-S1', 'fc', { loading: v }), rangeOf = v => G.bfListed(loaded(v), 'loading');
  eq('from its first number up to, not including, its last', [0, 0.049, 0.05, 0.38, 0.399, 0.4, 0.42, 0.449, 0.45, 2, 12.34].map(rangeOf), ['0.00', '0.00', '0.05', '0.35', '0.35', '0.40', '0.40', '0.40', '0.45', '2.00', '12.30']);
  const steps = [...Array(200)].map((_, i) => (i + 1) / 20);
  eq('every 0.05 up to 10 starts one; a hair under it is in the one before', [steps.filter(x => rangeOf(x) !== x.toFixed(2)), steps.filter(x => rangeOf(Number((x - 0.0001).toFixed(4))) !== (x - 0.05).toFixed(2))], [[], []]);
  eq('…as a float comes out, or stored as text', [0.1 + 0.2, 0.05 * 3, 0.7 * 0.5, '0.40', ' .4 '].map(rangeOf), ['0.30', '0.15', '0.35', '0.40', '0.40']);
  eq('…on either side', [G.bfListed(S1, 'anode_loading'), G.bfListed(S1, 'loading'), G.bfListed(E6, 'anode_loading')], ['0.10', '0.25', '2.00']);
  eq('words stored for one, or none: as they are', [rangeOf('low'), rangeOf(''), G.bfListed(S4, 'loading')], ['low', '', '']);
  eq('any other field as it is, a lot that reads as a loading too', [G.bfListed({ build: { values: { anode_lot: '0.42' } } }, 'anode_lot'), G.bfListed(S2, 'cathode_tape'), G.bfText('anode_lot', '0.42')], ['0.42', ' GDE', '0.42']);

  // ── passing ──
  const pass_ = sel => names(RUNS.filter(r => G.bfPasses(r, map(sel))));
  eq('nothing ticked: every sample', pass_({}).length, 6);
  eq('one value', pass_({ membrane: ['BM-15R'] }), ['BX7-S1', 'BX7-S2']);
  eq('two of one field: either', pass_({ membrane: ['BM-15R', 'BM-12'] }), ['BX7-S1', 'BX7-S2', 'BX6-S3']);
  eq('two fields: both', pass_({ membrane: ['BM-15R'], cathode_layer: ['GDE'] }), ['BX7-S2']);
  eq('not recorded: no build, or a build without it', pass_({ anode_type: [''] }), ['BX6-S4', 'BX6-S5']);
  eq('no tape with a GDE is not "not recorded"', [pass_({ cathode_tape: [' GDE'] }), pass_({ cathode_tape: [''] })], [['BX7-S2', 'BX6-S3', 'EL5-A6'], ['BX6-S4', 'BX6-S5']]);
  eq('a field left out, for its own counts', names(RUNS.filter(r => G.bfPasses(r, map({ membrane: ['BM-12'], loading: ['0.40'] }), 'membrane'))), ['BX7-S2', 'BX6-S3', 'BX6-S5', 'EL5-A6']);
  const MEASURED = [0.38, 0.4, 0.418, 0.449, 0.45, 'low'].map((v, i) => run('BX8-S' + (i + 1), 'fc', { membrane: 'BM-9', loading: v })).concat(S4);
  const within = sel => names(MEASURED.filter(r => G.bfPasses(r, map(sel))));
  eq('a range: the loadings in it, its first number but not its last', [within({ loading: ['0.40'] }), within({ loading: ['0.35', '0.45'] })], [['BX8-S2', 'BX8-S3', 'BX8-S4'], ['BX8-S1', 'BX8-S5']]);
  eq('…beside words, and none', [within({ loading: ['low'] }), within({ loading: [''] })], [['BX8-S6'], ['BX6-S4']]);
  eq('a field with no tick left asks nothing', names(RUNS.filter(r => G.bfPasses(r, new Map([['membrane', new Set()]])))).length, 6);

  // ── the values to tick ──
  const opts = (rows, sel, key) => G.bfOptions(rows, map(sel), key).map(o => [o.text, o.n]);
  eq('A–Z with numbers as numbers, Not recorded last', opts(RUNS, {}, 'membrane'), [['BM-9', 1], ['BM-12', 1], ['BM-15R', 2], ['BM-50E', 1], ['Not recorded', 1]]);
  eq('ranges by size, then words, then Not recorded', G.bfOrder(['2.00', '0.10', '', 'low', '0.05', '10.00', '1.95']), ['0.05', '0.10', '1.95', '2.00', '10.00', 'low', '']);
  eq('…each with the samples in it', opts(MEASURED, {}, 'loading'), [['0.35–0.40 mg/cm²', 1], ['0.40–0.45 mg/cm²', 3], ['0.45–0.50 mg/cm²', 1], ['low', 1], ['Not recorded', 1]]);
  eq('…one ticked that none is in now, still there', opts([S3], { loading: ['0.25'] }, 'loading'), [['0.25–0.30 mg/cm²', 0], ['0.40–0.45 mg/cm²', 1]]);
  eq('lots alike as numbers in an order of their own, whichever is ticked', [['ML-2', 'ML-02', 'ML-1'], ['ML-02', 'ML-2', 'ML-1']].map(v => G.bfOrder(v)), [['ML-1', 'ML-02', 'ML-2'], ['ML-1', 'ML-02', 'ML-2']]);
  eq('no tape before Not recorded, after the tapes', opts(RUNS, {}, 'cathode_tape'), [['CT-41', 1], ['None with a GDE', 3], ['Not recorded', 2]]);
  eq('counted under the other fields\' ticks, not its own', opts(RUNS, { membrane: ['BM-15R'], cathode_layer: ['GDE'] }, 'membrane'), [['BM-12', 1], ['BM-15R', 1], ['BM-50E', 1]]);
  eq('…so another field lists what goes with them', opts(RUNS, { membrane: ['BM-15R'] }, 'membrane_lot'), [['ML-02', 1], ['ML-04', 1]]);
  eq('a tick no sample has is still there to untick', opts([S3], { membrane: ['BM-15R'] }, 'membrane'), [['BM-12', 1], ['BM-15R', 0]]);
  eq('no sample: none', opts([], {}, 'membrane'), []);

  // ── the search ──
  const find = (all, rows, sel, q) => G.bfFind(all, rows, map(sel), q).map(g => [g.key].concat(g.opts.map(o => o.text + ' ' + o.n)));
  eq('a value in any field, in the table\'s order', find(RUNS, RUNS, {}, 'c230'), [['anode_type', 'GDL-C230 2'], ['cathode_type', 'GDL-C230 1']]);
  eq('…whatever its case, trimmed', find(RUNS, RUNS, {}, '  gl-1 '), [['anode_lot', 'GL-12 2'], ['cathode_lot', 'GL-11 1']]);
  eq('one the other filters leave out: 0', find(RUNS, [S3], {}, 'ML-0'), [['membrane_lot', 'ML-02 0', 'ML-04 0']]);
  eq('no tape and Not recorded are not values to find', find(RUNS, RUNS, {}, 'gde').map(g => g[0]), ['cathode_layer', 'cathode_type']);
  eq('nothing of that', find(RUNS, RUNS, {}, 'zz'), []);
  const ranges = q => find(MEASURED, MEASURED, {}, q).flatMap(g => g.slice(1).map(x => x.replace(' mg/cm²', '')));
  eq('a loading typed: the range it is in, with a 0 more or its unit, stored or not', ['0.40', '0.400', '0.41', '.44', '0.40 m', '0.40mg/cm²'].map(ranges), Array(6).fill(['0.40–0.45 3']));
  eq('…and the ranges of those it is part of, as they read', ['0.4', '0.44', '0.38'].map(ranges), [['0.40–0.45 3', '0.45–0.50 1'], ['0.40–0.45 3'], ['0.35–0.40 1']]);
  eq('…not one it is only the end of', ['0.3', '0.45', '2.05'].map(q => find(RUNS, RUNS, {}, q)), [[], [], []]);
  eq('…on either side', find(RUNS, RUNS, {}, '0.05'), [['anode_loading', '0.05–0.10 mg/cm² 1']]);
  eq('a range typed: the loadings in it, with a hyphen, a dash or spaces', ['0.35-0.45', '0.35–0.45', '0.35 - 0.45', '.35-.45 mg/cm²', '0.35 – 0.45 mg'].map(ranges), Array(5).fill(['0.35–0.40 1', '0.40–0.45 3']));
  eq('…its first number with it, not its last', ['0.25-0.35', '0.1-0.25'].map(q => find(RUNS, RUNS, {}, q)), [[['loading', '0.25–0.30 mg/cm² 1']], [['anode_loading', '0.10–0.15 mg/cm² 2']]]);
  eq('…one of the list\'s, or part of it', ['0.40-0.45', '0.40–0.45 mg/cm²', '0.40-'].map(ranges), Array(3).fill(['0.40–0.45 3']));
  eq('its unit: every range; letters of it alone: none', [ranges('mg'), ranges('gm'), ranges('lo')], [['0.35–0.40 1', '0.40–0.45 3', '0.45–0.50 1'], [], ['low 1']]);
  eq('…and only a loading: a lot is found as it is written', find([run('BX8-S2', 'fc', { anode_lot: '0040' })], [], {}, '40').concat(find([run('BX8-S2', 'fc', { anode_lot: '0040' })], [], {}, '40.0')), [['anode_lot', '0040 0']]);

  // ── the words ──
  const four = map({ membrane: ['BM-9', 'BM-15R', 'BM-12', 'BM-50E'] });
  eq('a field\'s ticks, past three the first two', [G.bfTicked(map({ membrane: ['BM-15R', 'BM-9'] }), 'membrane'), G.bfTicked(four, 'membrane')], ['BM-9, BM-15R', 'BM-9, BM-12 and 2 more']);
  const ticked = (...v) => G.bfTicked(map({ loading: v }), 'loading');
  eq('ranges ticked side by side read as one, whatever the order they were ticked in', [ticked('0.40'), ticked('0.40', '0.35'), ticked('0.10', '0.05', '0.15', '0.20')], ['0.40–0.45 mg/cm²', '0.35–0.45 mg/cm²', '0.05–0.25 mg/cm²']);
  eq('…those apart, words and Not recorded each on their own', [ticked('0.25', '0.40', '0.45'), ticked('0.40', '', 'low')], ['0.25–0.30 mg/cm², 0.40–0.50 mg/cm²', '0.40–0.45 mg/cm², low, Not recorded']);
  eq('…every pair up to 10', steps.slice(0, -1).filter(x => ticked((x + 0.05).toFixed(2), x.toFixed(2)) !== `${x.toFixed(2)}–${(x + 0.1).toFixed(2)} mg/cm²`), []);
  eq('the chips, in the table\'s order', G.bfChips(map({ loading: ['0.40', '0.45'], membrane: ['BM-9'], cathode_tape: [' GDE'] })),
     [['membrane', 'membrane', 'BM-9'], ['cathode_tape', 'cathode tape', 'None with a GDE'], ['loading', 'cathode loading', '0.40–0.50 mg/cm²']]);
  eq('the control: any, one field, several', [{}, { loading: ['0.40'] }, { loading: ['0.40'], membrane: [''] }].map(s => G.bfControlText(map(s))), ['Any', 'cathode loading 0.40–0.45 mg/cm²', '2 fields']);
  eq('a table cell: any, one, several', [G.bfCellText(map({}), 'membrane'), G.bfCellText(map({ membrane: ['BM-9'] }), 'membrane'), G.bfCellText(four, 'membrane')], ['Any', 'BM-9', '4 ticked']);
  eq('…a loading without its unit, side by side as one, else how many', [['0.40'], ['0.40', '0.35'], ['0.40', '0.30'], ['0.40', '0.35', ''], ['']].map(v => G.bfCellText(map({ loading: v }), 'loading')), ['0.40–0.45', '0.35–0.45', '2 ticked', '3 ticked', 'Not recorded']);
  eq('…a tape with a loading in its name: all of it', G.bfCellText(map({ anode_tape: ['CT 0.4 mg/cm² Pt'] }), 'anode_tape'), 'CT 0.4 mg/cm² Pt');

  // ── Recall ──
  G.set({ runs: RUNS });
  G.applyViewFilters();
  const pop = G.el('vfBuildPop');
  eq('nothing ticked: every sample, the control reads Any and stands untinted', [names(G.log().rows).length, plain(G.el('vf-build-val')), G.el('vf-build-wrap').classList.contains('set')], [6, 'Any', false]);
  eq('its list is drawn when it opens', pop.innerHTML, '');
  G.el('vfByPop').classList.add('show');
  G.bfToggle('rc');
  eq('open: the others closed', [pop.classList.contains('show'), G.el('vfByPop').classList.contains('show')], [true, false]);
  eq('its table, a row for each part with the anode before the cathode, every field Any, the first one listed', [pop.querySelectorAll('.bf-cell').map(b => b.dataset.bf), pop.querySelectorAll('.bf-cell').map(plain).filter(t => t !== 'Any'),
      cellOf(pop, 'membrane').classList.contains('open')], [['membrane', 'membrane_lot', 'anode_layer', 'cathode_layer', 'anode_type', 'cathode_type', 'anode_lot', 'cathode_lot', 'anode_tape', 'cathode_tape',
      'anode_tape_lot', 'cathode_tape_lot', 'anode_loading', 'loading'], [], true]);
  eq('…each under its own words', pop.querySelector('.bf-table').children.map(c => c.dataset.bf || plain(c)), ['Membrane', 'membrane', 'Membrane lot', 'membrane_lot', '', 'Anode', 'Cathode',
     'Layer', 'anode_layer', 'cathode_layer', 'Type', 'anode_type', 'cathode_type', 'Lot', 'anode_lot', 'cathode_lot', 'Tape', 'anode_tape', 'cathode_tape',
     'Tape lot', 'anode_tape_lot', 'cathode_tape_lot', 'Loading', 'anode_loading', 'loading']);
  eq('…the one listed said to be', pop.querySelectorAll('.bf-cell').filter(b => b.getAttribute('aria-pressed') === 'true').map(b => b.dataset.bf), ['membrane']);
  eq('…its help card named for it, nothing ticked to say', [cellOf(pop, 'anode_tape_lot').dataset.name, cellOf(pop, 'anode_tape_lot').dataset.note], ['Anode tape lot', undefined]);
  eq('the values', listed(pop), ['# membrane', ['BM-9', 1], ['BM-12', 1], ['BM-15R', 2], ['BM-50E', 1], ['Not recorded', 1]]);
  eq('nothing to clear', [pop.querySelector('.vf-popfoot button').disabled, plain(pop.querySelector('.bf-n'))], [true, 'any']);
  eq('its words\' keys', [cellOf(pop, 'loading').dataset.help, pop.querySelector('.vf-popfoot button').dataset.help], ['rc.build.field', 'rc.build.clear']);
  const row0 = pop.querySelector('.bf-opt');
  G.bfTick('rc', 'membrane', 'BM-15R');
  eq('a tick narrows the table', names(G.log().rows), ['BX7-S1', 'BX7-S2']);
  eq('…the control says it, tinted', [plain(G.el('vf-build-val')), G.el('vf-build-wrap').classList.contains('set')], ['membrane BM-15R', true]);
  eq('…its cell too, its own counts as they were', [plain(cellOf(pop, 'membrane')), cellOf(pop, 'membrane').classList.contains('set'), cellOf(pop, 'membrane').getAttribute('aria-label'), listed(pop)[3]],
     ['BM-15R', true, 'Membrane: BM-15R', ['BM-15R', 2, 'on']]);
  G.bfTick('rc', 'membrane', 'BM-9');
  eq('…two of them: how many in the cell, which in what it is called and on its card', [plain(cellOf(pop, 'membrane')), cellOf(pop, 'membrane').getAttribute('aria-label'), cellOf(pop, 'membrane').dataset.note], ['2 ticked', 'Membrane: BM-9, BM-15R', 'Ticked: BM-9, BM-15R.']);
  G.bfTick('rc', 'membrane', 'BM-9');
  ok('…written onto the list that is there, so its scroll and the focus stay', pop.querySelector('.bf-opt') === row0);
  eq('…something to clear', [pop.querySelector('.vf-popfoot button').disabled, plain(pop.querySelector('.bf-n'))], [false, '1 of 14 fields']);
  eq('its chip', /<span class="vf-chip"><span class="k">membrane<\/span>BM-15R<span class="x" aria-label="Remove this filter" data-help="rc\.chip\.x" onclick="bfClear\('rc', 'membrane'\)">×<\/span><\/span>/.test(G.el('vfChips').innerHTML), true);
  eq('Analysed by counts under it; its own list doesn\'t count itself', [names(G.log().by[1]), names(G.log().by[0]).length, names(G.BF_AT.rc.rows).length], [['BX7-S1', 'BX7-S2'], 6, 6]);
  G.bfPick('rc', 'loading');
  eq('another field: what goes with the first', [listed(pop), cellOf(pop, 'loading').classList.contains('open'), cellOf(pop, 'membrane').classList.contains('open')],
     [['# cathode loading', ['0.25–0.30 mg/cm²', 1], ['0.40–0.45 mg/cm²', 1], '! A range includes its first number, not its last.'], true, false]);
  G.bfTick('rc', 'loading', '0.40');
  eq('both hold', [names(G.log().rows), plain(G.el('vf-build-val')), pop.querySelectorAll('.bf-cell.set').map(plain)], [['BX7-S2'], '2 fields', ['BM-15R', '0.40–0.45']]);
  eq('the cell says the rest of it to a screen reader and in its card', [cellOf(pop, 'loading').getAttribute('aria-label'), cellOf(pop, 'loading').dataset.note], ['Cathode loading: 0.40–0.45 mg/cm²', 'Ticked: 0.40–0.45 mg/cm².']);
  eq('the switch\'s numbers count under it', G.el('vfFamily').querySelectorAll('.vf-famn').map(plain), ['1', '0', '1']);
  G.bfTick('rc', 'loading', '0.40');
  eq('unticked: the field is let go', [names(G.log().rows), [...G.get('VF_BUILD').keys()]], [['BX7-S1', 'BX7-S2'], ['membrane']]);

  // its search
  G.bfSearch('rc', 'gl-1');
  eq('the search lists every field\'s', [listed(pop), pop.querySelectorAll('.bf-cell.open').length], [['# anode lot', ['GL-12', 2], '# cathode lot', ['GL-11', 1]], 0]);
  const found = pop.querySelector('.bf-opt');
  G.bfTick('rc', 'cathode_lot', 'GL-11');
  ok('a tick there keeps the list as it is', pop.querySelector('.bf-opt') === found);
  eq('…though its counts change', [listed(pop), names(G.log().rows)], [['# anode lot', ['GL-12', 1], '# cathode lot', ['GL-11', 1, 'on']], ['BX7-S1']]);
  G.bfSearch('rc', 'ML-');
  eq('one the filters leave out is dimmed, at 0', pop.querySelectorAll('.bf-opt').map(o => [plain(o.querySelector('.bf-l')), o.classList.contains('zero')]), [['ML-02', false], ['ML-04', true], ['ML-10', true]]);
  const lot = pop.querySelector('.bf-opt');
  G.bfTick('rc', 'cathode_lot', 'GL-11');
  eq('…and no longer, once they leave it in: the same list, written over (the membrane still leaves one out)', [pop.querySelectorAll('.bf-opt.zero').length, listed(pop).slice(1), pop.querySelector('.bf-opt') === lot], [1, [['ML-02', 1], ['ML-04', 1], ['ML-10', 0]], true]);
  G.bfTick('rc', 'cathode_lot', 'GL-11');
  G.bfSearch('rc', 'zz<b>');
  eq('nothing found says so, as typed', listed(pop), ['! No cell build here has “zz<b>”.']);
  pop.querySelector('.bf-find input').value = 'zz';
  G.bfPick('rc', 'membrane');
  eq('a field picked empties the search', [pop.querySelector('.bf-find input').value, listed(pop)[0]], ['', '# membrane']);

  // clearing
  G.bfClear('rc', 'membrane');
  eq('a chip\'s × clears its field alone', [...G.get('VF_BUILD').keys()], ['cathode_lot']);
  G.bfClear('rc');
  eq('Clear clears every field, its card saying nothing of what was ticked', [G.get('VF_BUILD').size, names(G.log().rows).length, plain(G.el('vf-build-val')), G.el('vfChips').innerHTML, cellOf(pop, 'cathode_lot').dataset.note], [0, 6, 'Any', '', undefined]);
  G.bfTick('rc', 'membrane', 'BM-9');
  G.set({ cf: { build: map({ membrane: ['BM-12'] }) } });
  G.clearAllFilters();
  eq('…and so does Clear all, Comparisons\' ticks left alone', [G.get('VF_BUILD').size, names(G.log().rows).length, G.get('CF').build.size], [0, 6, 1]);
  G.set({ cf: { build: new Map() } });

  // the keyboard kept in the list
  const clear = pop.querySelector('.vf-popfoot button'), where = () => G.doc.activeElement.dataset.bf || G.doc.activeElement.dataset.v || G.doc.activeElement.tagName;
  G.bfTick('rc', 'membrane', 'BM-9'); clear.focus(); G.bfClear('rc');
  eq('Clear, off once it has cleared: on to the field listed, nothing scrolled', [where(), G.doc.scrolledTo], ['membrane', null]);
  G.el('vf-stand').value = 'FCTS 3'; G.bfTick('rc', 'membrane', 'BM-15R');
  const gone = pop.querySelectorAll('input').filter(x => x.dataset.v === 'BM-15R')[0];
  gone.focus(); G.bfTick('rc', 'membrane', 'BM-15R');
  eq('a value no sample has, unticked: gone, and on to its field', [listed(pop), where()], [['# membrane', ['BM-9', 1], ['BM-12', 1]], 'membrane']);
  G.el('vf-stand').value = '';
  G.bfSearch('rc', 'BM-'); G.bfTick('rc', 'membrane', 'BM-9'); clear.focus(); G.bfClear('rc');
  eq('…with the search on: to the search', where(), 'INPUT');
  G.bfTick('rc', 'membrane', 'BM-9'); pop.querySelectorAll('.bf-opt input')[1].focus(); G.bfTick('rc', 'membrane', 'BM-9');
  eq('…where nothing is lost it is left alone', where(), 'BM-12');
  G.doc.body.focus(); G.bfTick('rc', 'membrane', 'BM-9'); G.bfClear('rc');
  eq('…nor taken from elsewhere', G.doc.activeElement === G.doc.body, true);
  G.bfPick('rc', 'membrane');

  // with the other filters
  G.el('vf-stand').value = 'FCTS 3'; G.applyViewFilters();
  eq('the list counts what the other filters leave', listed(pop), ['# membrane', ['BM-9', 1], ['BM-12', 1]]);
  G.el('vf-stand').value = '';
  G.set({ by: new Set([DANA]) }); G.applyViewFilters();
  eq('…Analysed by too', listed(pop), ['# membrane', ['BM-15R', 1]]);
  G.set({ by: new Set(), fam: 'elx' }); G.applyViewFilters();
  eq('a kind of sample: its own values', [listed(pop), names(G.BF_AT.rc.all)], [['# membrane', ['BM-50E', 1]], ['EL5-A6']]);
  G.bfTick('rc', 'membrane', 'BM-50E'); G.set({ fam: 'fc' }); G.applyViewFilters();
  eq('switched to the other: the tick stays, in sight', [names(G.log().rows), listed(pop).slice(-2), G.el('vfFamily').querySelectorAll('.vf-famn').map(plain)], [[], [['BM-50E', 0, 'on'], ['Not recorded', 1]], ['0', '1', '1']]);
  G.set({ fam: '', build: map({ anode_type: ['GDL-C230'] }), ana: new Set(['elx_polcurve']) }); G.applyViewFilters();
  eq('with an analysis none of them has', [names(G.log().rows), names(G.BF_AT.rc.rows)], [[], ['EL5-A6']]);
  G.set({ ana: new Set(), claim: true, build: map({ membrane: ['BM-9'] }), runs: RUNS.concat([run('BX6-S6', 'fc', { membrane: 'BM-12' }, { by: [] })]) }); G.applyViewFilters();
  eq('claiming: it still narrows, and counts the samples to claim', [names(G.log().rows), names(G.BF_AT.rc.rows)], [['BX6-S5'], ['BX6-S5', 'BX6-S6']]);
  G.set({ claim: false, build: new Map(), runs: RUNS }); G.applyViewFilters();

  // a history read again while it is open
  G.bfPick('rc', 'membrane_lot');
  const body = pop.querySelector('.vf-popbody');
  body.scrollTop = 40;
  body.querySelectorAll('input')[1].focus();
  eq('a box has the focus', G.doc.activeElement.dataset.v, 'ML-04');
  G.set({ runs: RUNS.concat([run('BX8-S7', 'fc', { membrane: 'BM-15R', membrane_lot: 'ML-03' })]) }); G.applyViewFilters();
  eq('new values come in, the focus and the scroll where they were, the focus scrolling nothing', [listed(pop).slice(1, 4), G.doc.activeElement.dataset.v, body.scrollTop, G.doc.scrolledTo], [[['ML-02', 1], ['ML-03', 1], ['ML-04', 1]], 'ML-04', 40, null]);
  G.bfPick('rc', 'membrane');
  eq('another field starts at its top', body.scrollTop, 0);
  G.set({ runs: [S4] }); G.applyViewFilters();
  eq('no build in sight', listed(pop), ['# membrane', ['Not recorded', 1], '! No sample here has one stored.']);
  G.set({ runs: [] }); G.applyViewFilters();
  eq('no sample', listed(pop), ['# membrane', '! No samples to choose from.']);
  G.bfPick('rc', 'cathode_tape'); G.set({ runs: [S2] }); G.applyViewFilters();
  eq('a tape on GDEs alone: said by its layer', listed(pop), ['# cathode tape', ['None with a GDE', 1]]);
  const nasty = '<img src=x onerror="1">&\'';
  G.set({ runs: [run('BX8-S8', 'fc', { membrane: nasty })] }); G.bfPick('rc', 'membrane'); G.applyViewFilters();
  eq('a value is text, never markup', [body.querySelectorAll('img').length, listed(pop)[1][0], body.innerHTML.includes('<img')], [0, '<img src=x onerror="1">&\'', false]);
  G.bfTick('rc', 'membrane', nasty);
  eq('…on the control, in its cell and in its chip too', [G.el('vf-build-val').children.length, plain(G.el('vf-build-val')), cellOf(pop, 'membrane').children.length, G.el('vfChips').querySelectorAll('img').length, plain(G.el('vfChips')).includes(nasty)],
     [0, 'membrane ' + nasty, 0, 0, true]);
  G.bfClear('rc');

  // Escape
  G.bfKey({ key: 'a' }, 'rc');
  eq('another key leaves it open', pop.classList.contains('show'), true);
  G.bfKey({ key: 'Escape' }, 'rc');
  eq('Escape closes it and goes back to its control', [pop.classList.contains('show'), G.doc.activeElement.id], [false, 'vf-build-wrap']);
  G.doc.body.focus(); G.bfKey({ key: 'Escape' }, 'rc');
  eq('…with the list closed it does nothing', G.doc.activeElement === G.doc.body, true);
  // (the tab as tall as it is held, once the list is shown)
  Object.defineProperty(G.el('view-view'), 'offsetHeight', { get: () => (pop.classList.contains('show') ? 3000 : 140) });
  G.set({ runs: RUNS }); G.applyViewFilters();
  G.bfToggle('rc'); G.bfSearch('rc', 'ml'); G.bfToggle('rc'); G.bfToggle('rc');
  eq('opened again: its search empty, the field as it was', [pop.querySelector('.bf-find input').value, listed(pop)[0]], ['', '# membrane']);
  eq('its tab keeps the height it had while it is open', G.el('view-view').style['--bf-h'], '140px');
  G.bfToggle('rc');
  eq('closed again', pop.classList.contains('show'), false);

  // where it stands (the fake page lays nothing out: its place is given)
  const at = (left, width, place) => { pop.rect = { left, top: 200, width, height: 400 }; const p = G.bfPlace(pop, place); return [pop.style.left, pop.style.top || '', p]; };
  eq('room to the right: under its control', at(100, 620), ['0px', '', { x: 100, y: 200 }]);
  eq('less: moved left as far as the window needs', at(800, 620), ['-232px', '', { x: 568, y: 200 }]);
  G.doc.documentElement.clientWidth = 400;
  eq('a window too narrow for it: from its left edge', at(60, 390), ['-48px', '', { x: 12, y: 200 }]);
  G.doc.documentElement.clientWidth = 1200;
  eq('ticked in, its control moved left: it stays where it opened', at(700, 620, { x: 568, y: 200 })[0], '-132px');
  pop.offsetTop = 40; G.win.scrollY = 300;
  G.win.scrollX = 50;
  eq('…or the page scrolled sideways', at(500, 620, { x: 568, y: 500 })[0], '18px');
  G.win.scrollX = 0;
  eq('…down a row, or the page scrolled', at(568, 620, { x: 568, y: 460 }).slice(0, 2), ['0px', '0px']);
  pop.offsetTop = 0; G.win.scrollY = 0;
  G.bfToggle('rc');
  pop.rect = { left: 100, top: 200, width: 620, height: 400 }; G.BF_AT.rc.place = { x: 130, y: 200 };
  G.bfTick('rc', 'membrane', 'BM-9');
  eq('a tick puts it back', pop.style.left, '30px');
  pop.rect = { left: 90, top: 200, width: 620, height: 400 };
  G.bfClear('rc');
  eq('…and so does Clear', pop.style.left, '40px');
  G.bfToggle('rc');

  // ── Comparisons ──
  G = load(page, { email: ALEX, name: 'Alex Kim' });
  const cp = G.el('cfBuildPop'), rowsIn = () => G.el('cmpPick').querySelectorAll('.cmp-pname').map(plain);
  G.set({ runs: RUNS });
  G.cmpRenderPick();
  eq('every sample of the chart type', rowsIn(), ['BX7-S1', 'BX7-S2', 'BX6-S3', 'BX6-S4', 'BX6-S5']);
  G.bfToggle('cmp');
  eq('its list: the chart type\'s samples', [listed(cp), cellOf(cp, 'membrane').dataset.help, cp.querySelector('.vf-popfoot button').dataset.help],
     [['# membrane', ['BM-9', 1], ['BM-12', 1], ['BM-15R', 2], ['Not recorded', 1]], 'cmp.build.field', 'cmp.build.clear']);
  G.bfTick('cmp', 'membrane', 'BM-15R');
  eq('a tick narrows the list', [rowsIn(), plain(G.el('cfBuildVal')), G.el('cfw-build').classList.contains('set')], [['BX7-S1', 'BX7-S2'], 'membrane BM-15R', true]);
  eq('…with its chip', /<span class="k">membrane<\/span>BM-15R\s*<span class="x" data-help="cmp\.chip\.x" onclick="cmpClearFilter\('build:membrane'\)">/.test(G.el('cmpFChips').innerHTML), true);
  eq('Recall\'s is its own', G.get('VF_BUILD').size, 0);
  G.bfSearch('cmp', 'BM-');
  eq('its search looks in the chart type\'s samples', listed(cp).slice(1).map(o => o[0]), ['BM-9', 'BM-12', 'BM-15R']);
  G.bfPick('cmp', 'membrane');
  G.bfKey({ key: 'Escape' }, 'cmp');
  eq('Escape goes back to its own control', [cp.classList.contains('show'), G.doc.activeElement.id], [false, 'cfw-build']);
  G.bfToggle('cmp');
  G.set({ cf: { by: new Set([DANA]) } }); G.cmpRenderPick();
  eq('with Analysed by: both, each list counting under the other', [rowsIn(), names(G.log().cby[1]), listed(cp).slice(1)], [['BX7-S2'], ['BX7-S1', 'BX7-S2'], [['BM-15R', 1, 'on']]]);
  G.set({ cf: { by: new Set(), stand: 'FCTS 3' } }); G.cmpRenderPick();
  eq('…and under the stand', [rowsIn(), listed(cp).slice(1)], [[], [['BM-9', 1], ['BM-12', 1], ['BM-15R', 0, 'on']]]);
  G.set({ cf: { stand: '' } });
  G.bfTick('cmp', 'loading', '0.40');
  G.cmpClearFilter('build:membrane');
  eq('a chip\'s × clears its field alone', [[...G.get('CF').build.keys()], rowsIn()], [['loading'], ['BX7-S2', 'BX6-S3', 'BX6-S5']]);
  G.cmpClearFilters();
  eq('Clear filters clears it', [G.get('CF').build.size, rowsIn().length], [0, 5]);
  G.bfTick('cmp', 'membrane', 'BM-9'); G.bfClear('cmp');
  eq('Clear in its list', [G.get('CF').build.size, rowsIn().length], [0, 5]);
  const noOne = load(page, null);
  noOne.set({ runs: RUNS, cf: { by: new Set([DANA]) } });
  noOne.cmpRenderPick(); noOne.bfToggle('cmp'); noOne.bfTick('cmp', 'membrane', 'BM-12');
  eq('with no sign-in it is there all the same, Analysed by asking nothing', noOne.el('cmpPick').querySelectorAll('.cmp-pname').map(plain), ['BX6-S3']);

  // ── the custom plot's list ──
  const cpRows = () => G.el('cmpPick').querySelectorAll('.cp-pname').map(e => plain(e.querySelector('.n')));
  G.set({ type: 'custom', runs: RUNS.concat([run('BX9-S9', 'fc', { membrane: 'BM-15R' }, { nov1: true }), run('BX9-S8', 'fc', { membrane: 'BM-12' }, { nov1: true, by: [DANA] })]) });
  G.cmpRenderPick();
  eq('its list, and what isn\'t listed', [cpRows(), plain(G.el('cmpNote'))], [['BX7-S1', 'BX7-S2', 'BX6-S3', 'BX6-S4', 'BX6-S5'], 'Not listed, having none of the y quantities: BX9-S9; BX9-S8.']);
  G.bfTick('cmp', 'membrane', 'BM-15R');
  eq('a tick narrows it, and names only what it asks for', [cpRows(), plain(G.el('cmpNote')), plain(G.el('cfBuildVal'))], [['BX7-S1', 'BX7-S2'], 'Not listed, having none of the y quantities: BX9-S9.', 'membrane BM-15R']);
  eq('…its own counts as they were', listed(cp), ['# membrane', ['BM-9', 1], ['BM-12', 1], ['BM-15R', 2, 'on'], ['Not recorded', 1]]);
  eq('its chip', G.el('cmpFChips').innerHTML.includes("cmpClearFilter('build:membrane')"), true);
  G.set({ runs: RUNS.concat([run('BX9-S7', 'fc', { membrane: 'BM-77' }, { nov1: true })]) }); G.cmpRenderPick(); G.bfSearch('cmp', 'BM-7');
  eq('its search finds what a sample that isn\'t listed is made with, at 0', listed(cp).slice(1), [['BM-77', 0]]);
  G.set({ runs: RUNS.concat([run('BX9-S9', 'fc', { membrane: 'BM-15R' }, { nov1: true })]) }); G.bfPick('cmp', 'membrane'); G.cmpRenderPick();
  G.set({ cf: { by: new Set([DANA]) } }); G.cmpRenderPick();
  eq('with Analysed by: both, each list counting under the other', [cpRows(), names(G.log().cby[1]), listed(cp).slice(1), plain(G.el('cmpNote'))], [['BX7-S2'], ['BX7-S1', 'BX7-S2'], [['BM-15R', 1, 'on']], '']);
  G.set({ cf: { by: new Set() }, x: { key: 'cyc' } }); G.cmpRenderPick();
  eq('against RH cycles: the tests it asks for without any', plain(G.el('cmpNote')), 'Not listed against RH cycles: BX7-S1, BX7-S2, BX9-S9 — no RH cycles counted (RH held steady).');

  // ── the page's markup and rules ──
  const pos = x => page.indexOf(x);
  ok('Recall: after Stand, before Analysed by', pos('id="vf-stand-wrap"') < pos('id="vf-build-wrap"') && pos('id="vf-build-wrap"') < pos('id="vf-by-wrap"'));
  ok('Comparisons: after Show, before Analysed by', pos('id="cfw-has"') < pos('id="cfw-build"') && pos('id="cfw-build"') < pos('id="cfw-by"'));
  eq('each reached and opened from the keyboard, Escape heard on it and in its list', [['vf-build-wrap', 'rc', 'vfBuildPop'], ['cfw-build', 'cmp', 'cfBuildPop']].map(([id, tab, list]) =>
    new RegExp(`id="${id}"[^>]*onclick="bfToggle\\('${tab}'\\)"\\s+tabindex="0" role="button" aria-haspopup="true" onkeydown="ownKeyOpen\\(event, \\(\\) => bfToggle\\('${tab}'\\)\\)">`).test(page)
    && anchorOf(page, id).startsWith(`<span class="vf-anchor" onkeydown="bfKey(event, '${tab}')">`) && anchorOf(page, id).includes(`<div class="vf-pop bf-pop" id="${list}"></div>`)), [true, true]);
  ok('a click on its control doesn\'t close what it opened', /ev\.target\.closest\('#cfw-cond'\) \|\| ev\.target\.closest\('#vf-build-wrap'\)\s*\|\| ev\.target\.closest\('#cfw-build'\)/.test(page));
  ok('Comparisons\' card lets its lists out while one is open, and only then', page.includes('  .section:has(.vf-pop.show) { overflow: visible; }') && /id="view-compare">\s*<div class="section">/.test(page));
  ok('the control no longer than its line, a long value wrapped, the list no taller than its table', ['.bf-val { max-width: 210px; overflow: hidden; text-overflow: ellipsis; }', '.bf-opt .bf-l { min-width: 0; overflow-wrap: anywhere; }',
    '.bf-pop .vf-popbody { flex: 1 1 0; min-width: 0; max-height: 292px; }', '.bf-opt.zero:not(.on) { opacity: .55; }'].every(r => page.includes('  ' + r)));
  ok('in a narrow window the table over the values', /@media \(max-width: 640px\) \{\s*\.bf-main \{ flex-direction: column; \}/.test(page));
  ok('resized with it open: under its control again', /window\.addEventListener\('resize', \(\) => Object\.keys\(BF_TABS\)\.forEach\(tab => \{\s*const pop = document\.getElementById\(BF_TABS\[tab\]\.pop\);\s*if \(pop\.classList\.contains\('show'\)\) BF_AT\[tab\]\.place = bfPlace\(pop\);/.test(page));
  ok('its tab keeps its height while the list is open', page.includes('.tabview:has(.bf-pop.show) { min-height: var(--bf-h, 0); }'));
}

checks(PAGE);

// ── small breaks that the checks above must catch ───────────────────────────────────────────────────────────────────
const MUTANTS = [
  ['a loading as it was stored', "  if (text) return /loading$/.test(key) && isFinite(text) ? lkValueText(Number(text), '') : text;", '  if (text) return text;'],
  ['a lot read as a number', "/loading$/.test(key) && isFinite(text) ? lkValueText", 'isFinite(text) ? lkValueText'],
  ['no tape with a GDE taken for not recorded', "  return sbBare(layer) ? ' ' + layer : '';", "  return '';"],
  ['a tape\'s lot on a GDE not recorded', "  const side = SB_SIDES.find(s => key === sbKey(s, 'tape') || key === sbKey(s, 'tape_lot'));\n  const layer", "  const side = SB_SIDES.find(s => key === sbKey(s, 'tape'));\n  const layer"],
  ['every field read as if on a GDE', "  const side = SB_SIDES.find(s => key === sbKey(s, 'tape') || key === sbKey(s, 'tape_lot'));\n  const layer", "  const side = SB_SIDES.find(s => key.startsWith(s));\n  const layer"],
  ['any field enough', '    if (key !== but && want.size && !want.has(bfListed(entry, key))) return false;\n  }\n  return true;', '    if (key !== but && want.size && want.has(bfListed(entry, key))) return true;\n  }\n  return !sel.size;'],
  ['its own counts under its own ticks', "    if (!bfPasses(r, sel, key)) return;\n    const v = bfListed(r, key);", "    if (!bfPasses(r, sel)) return;\n    const v = bfListed(r, key);"],
  ['counts under no other field', "    if (!bfPasses(r, sel, key)) return;\n    const v = bfListed(r, key);", "    const v = bfListed(r, key);"],
  ['ranges of 0.1', 'const BF_RANGE = 0.05;', 'const BF_RANGE = 0.1;'],
  ['a range with its last number, not its first', 'Math.floor(Number(loading) / BF_RANGE + 1e-6)', '(Math.ceil(Number(loading) / BF_RANGE - 1e-6) - 1)'],
  ['the nearest 0.05', 'Math.floor(Number(loading) / BF_RANGE + 1e-6)', 'Math.round(Number(loading) / BF_RANGE)'],
  ['a range\'s first number lost to a float', 'Math.floor(Number(loading) / BF_RANGE + 1e-6)', 'Math.floor(Number(loading) / BF_RANGE)'],
  ['a range that ends where it starts', 'return (Number(range) + BF_RANGE).toFixed(2);', 'return range;'],
  ['a lot read as a loading', "  return /loading$/.test(key) && value !== '' && isFinite(value);", "  return value !== '' && isFinite(value);"],
  ['words for a loading put in a range', "  return /loading$/.test(key) && value !== '' && isFinite(value);", "  return /loading$/.test(key) && value !== '';"],
  ['none stored put in the first range', "  return /loading$/.test(key) && value !== '' && isFinite(value);", '  return /loading$/.test(key) && isFinite(value);'],
  ['a tick by the loading itself', '!want.has(bfListed(entry, key))) return false;', '!want.has(bfValue(entry, key))) return false;'],
  ['a count by the loading itself', "    if (!bfPasses(r, sel, key)) return;\n    const v = bfListed(r, key);", "    if (!bfPasses(r, sel, key)) return;\n    const v = bfValue(r, key);"],
  ['a tick no sample has dropped', '  const n = new Map([...(sel.get(key) || [])].map(v => [v, 0]));\n  rows', '  const n = new Map();\n  rows'],
  ['values in the order of their letters', 'rank(a) - rank(b) || text(a).localeCompare(text(b), undefined, { numeric: true })\n', 'rank(a) - rank(b)\n'],
  ['numbers in the order of their digits', 'text(a).localeCompare(text(b), undefined, { numeric: true })\n', 'text(a).localeCompare(text(b))\n'],
  ['lots alike as numbers in the order ticked', "\n    || (a < b ? -1 : a > b ? 1 : 0));", ');'],
  ['Not recorded first', "  const rank = v => (!v ? 2 : v[0] === ' ' ? 1 : 0);", "  const rank = v => (!v ? -1 : v[0] === ' ' ? 1 : 0);"],
  ['the search case by case', ' : v.toLowerCase().includes(want));', ' : v.includes(want));'],
  ['the search untrimmed', "  const want = q.trim().toLowerCase();", "  const want = q.toLowerCase();"],
  ['the search finds no-tape', "  const hit = (key, v) => v && v[0] !== ' ' && (", '  const hit = (key, v) => v && ('],
  ['the search in what is listed alone', '    const found = all.filter(r => hit(', '    const found = rows.filter(r => hit('],
  ['the search shows fields with nothing', '.filter(g => g.opts.length);\n}\n\n// A field\'s ticks', ';\n}\n\n// A field\'s ticks'],
  ['a loading found only as it reads', 'return loading.includes(typed) || range === bfRange(from);', 'return loading.includes(typed);'],
  ['a loading found only by the range it is in', 'return loading.includes(typed) || range === bfRange(from);', 'return range === bfRange(from);'],
  ['a lot found by its number', '(bfRanged(key, v) ? bfFindsLoading(v, want) :', '(isFinite(v) ? bfFindsLoading(v, want) :'],
  ['a range typed not read', ' || (Number(loading) >= from && Number(loading) < to);', ';'],
  ['a range typed with its last number', '(Number(loading) >= from && Number(loading) < to)', '(Number(loading) >= from && Number(loading) <= to)'],
  ['a range typed without its first', '(Number(loading) >= from && Number(loading) < to)', '(Number(loading) > from && Number(loading) < to)'],
  ['a loading typed with its unit not read', ".replace(/\\s*m(g.*)?$/, '')", ''],
  ['a dash typed not read', 'want.replace(/\\s*[–-]\\s*/g, \'-\')', 'want'],
  ['letters of the unit found', "replace('–', '-').includes(text)", "replace('–', '-').includes(typed)"],
  ['a range found by its label\'s end', '  if (to === undefined && !isNaN(from)) return loading.includes(typed) || range === bfRange(from);\n', '  if (to === undefined && !isNaN(from) && range === bfRange(from)) return true;\n'],
  ['a range found and its loading listed', '.map(r => bfListed(r, key));\n    return { key, opts', '.map(r => bfValue(r, key));\n    return { key, opts'],
  ['ranges side by side each on its own', "    if (end && last && last[1] === v) last[1] = end; else read.push([v, end]);", '    read.push([v, end]);'],
  ['ranges apart read as one', 'if (end && last && last[1] === v) last[1]', 'if (end && last && last[1]) last[1]'],
  ['a cell with the unit it has no room for', "/loading$/.test(key) ? read[0].replace(' mg/cm²', '') : read[0];", 'read[0];'],
  ['a name cut at its loading', "/loading$/.test(key) ? read[0].replace(' mg/cm²', '') : read[0];", "read[0].replace(' mg/cm²', '');"],
  ['ranges with no word on their ends', "    : !q && groups[0].opts.some(o => bfRanged(o.key, o.v)) ? 'A range includes its first number, not its last.'\n", ''],
  ['that word under every field', "    : !q && groups[0].opts.some(o => bfRanged(o.key, o.v)) ? 'A range", "    : !q && groups[0].opts.some(o => o.v) ? 'A range"],
  ['the control silent about several', "  return !on.length ? 'Any' : on.length === 1 ? `${on[0][1]} ${on[0][2]}` : `${on.length} fields`;", "  return !on.length ? 'Any' : `${on[0][1]} ${on[0][2]}`;"],
  ['chips in the order ticked', '  return BF_KEYS.filter(key => sel.has(key)).map(key =>', '  return [...sel.keys()].map(key =>'],
  ['a cell silent about several', "read.length > 1 ? `${n} ticked` : /loading", '/loading'],
  ['a card with no name', '    b.dataset.name = name;  ', '    '],
  ['a card with nothing of what is ticked', '    if (ticked) b.dataset.note', '    if (false) b.dataset.note'],
  ['a card with what was ticked before', '; else delete b.dataset.note;', ';'],
  ['the field listed not said to be', "    b.setAttribute('aria-pressed', String(!q && key === at.key));", "    b.setAttribute('aria-pressed', 'false');"],
  ['Layer and Type taken for each other', "const BF_ROWS = [['layer', 'Layer'], ['type', 'Type'],", "const BF_ROWS = [['layer', 'Type'], ['type', 'Layer'],"],
  ['the anode under Cathode', '<span class="bf-side">Anode</span><span class="bf-side">Cathode</span>', '<span class="bf-side">Cathode</span><span class="bf-side">Anode</span>'],
  ['a value put in as markup', '    + `<span class="bf-l">${escapeHtml(o.text)}</span>', '    + `<span class="bf-l">${o.text}</span>'],
  ['a value unescaped in its box', 'data-v="${escapeAttr(o.v)}"', 'data-v="${o.v}"'],
  ['a tick redraws nothing', '  if (want.size) sel.set(key, want); else sel.delete(key);\n  bfRedraw(tab);', '  if (want.size) sel.set(key, want); else sel.delete(key);'],
  ['an emptied field kept', '  if (want.size) sel.set(key, want); else sel.delete(key);\n  bfRedraw(tab);', '  sel.set(key, want);\n  bfRedraw(tab);'],
  ['a tick that never comes off', '  want.has(value) ? want.delete(value) : want.add(value);', '  want.add(value);'],
  ['a chip\'s × clearing every field', '  if (key) sel.delete(key); else sel.clear();', '  sel.clear();'],
  ['Clear clearing none', '  if (key) sel.delete(key); else sel.clear();', '  if (key) sel.delete(key);'],
  ['the list rebuilt at every tick', '  if (body.dataset.sig !== sig) {', '  if (true) {'],
  ['the list never rebuilt', '  if (body.dataset.sig !== sig) {', "  if (!body.dataset.sig) {"],
  ['the focus lost as values come in', '    if (box) box.focus({ preventScroll: true });\n    return;', '    return;'],
  ['…or scrolling the list and the page to it', '    if (box) box.focus({ preventScroll: true });\n    return;', '    if (box) box.focus();\n    return;'],
  ['the scroll lost as values come in', '    body.scrollTop = top;', '    body.scrollTop = 0;'],
  ['another field opened down where the last one was', '    const view = JSON.stringify([q, at.key]), top = body.dataset.view === view ? body.scrollTop : 0;', '    const view = JSON.stringify([q, at.key]), top = body.scrollTop;'],
  ['counts not written over', "    row.querySelector('.vf-unit').textContent = String(opts[i].n);", ''],
  ['ticks not written over', "    row.classList.toggle('zero', !opts[i].n);\n    if (box.checked !== on) box.checked = on;", "    row.classList.toggle('zero', !opts[i].n);"],
  ['the dimming not written over', "    row.classList.toggle('zero', !opts[i].n);", ''],
  ['the cells left as they were', '    if (b.textContent !== text) b.textContent = text;', "    if (!b.textContent) b.textContent = text;"],
  ['the control untinted', "  document.getElementById(T.wrap).classList.toggle('set', sel.size > 0);\n  if (!pop", '  if (!pop'],
  ['Clear always off', "  pop.querySelector('.vf-popfoot button').disabled = !sel.size;\n\n", "  pop.querySelector('.vf-popfoot button').disabled = true;\n\n"],
  ['a field picked under a search still on', '  Object.assign(BF_AT[tab], { key, q: \'\' });', '  Object.assign(BF_AT[tab], { key });'],
  ['the search box keeping what it had', "  if (box) box.value = '';\n  bfDraw(tab);", '  bfDraw(tab);'],
  ['opened with the last search', "  BF_AT[tab].q = '';\n  bfDraw(tab);", '  bfDraw(tab);'],
  ['another list left open', '  vfTogglePop(pop.id);', "  pop.classList.toggle('show');"],
  ['any key closing it', "  if (ev.key !== 'Escape' || !pop.classList.contains('show')) return;", "  if (!pop.classList.contains('show')) return;"],
  ['Escape taken with the list closed', "  if (ev.key !== 'Escape' || !pop.classList.contains('show')) return;", "  if (ev.key !== 'Escape') return;"],
  ['Escape not heard on the control', `<span class="vf-anchor" onkeydown="bfKey(event, 'rc')">`, '<span class="vf-anchor">'],
  ['the keyboard lost with what had it', '  if (had && (!pop.contains(now) || now.disabled)) {', '  if (false) {'],
  ['…with Clear, once it is off', '  if (had && (!pop.contains(now) || now.disabled)) {', '  if (had && !pop.contains(now)) {'],
  ['…taken from elsewhere', '  if (had && (!pop.contains(now) || now.disabled)) {', '  if (!pop.contains(now) || now.disabled) {'],
  ['…or from what still has it', '  if (had && (!pop.contains(now) || now.disabled)) {', '  if (had) {'],
  ['Escape leaving the focus in the closed list', '  document.getElementById(BF_TABS[tab].wrap).focus();', ''],
  ['past the window\'s right edge', '  const dx = Math.round(Math.max(12 - r.left, Math.min(place ? place.x - x : 0, room)))', '  const dx = Math.round(Math.max(12 - r.left, place ? place.x - x : 0))'],
  ['past its left edge', '  const dx = Math.round(Math.max(12 - r.left, Math.min(place ? place.x - x : 0, room)))', '  const dx = Math.round(Math.min(place ? place.x - x : 0, room))'],
  ['moving with its control', "  if (!pop.classList.contains('show')) return;\n  bfPlace(pop, BF_AT[tab].place);", "  if (!pop.classList.contains('show')) return;"],
  ['the page\'s own scroll sideways forgotten', 'x = r.left + window.scrollX, y', 'x = r.left, y'],
  ['placed afresh at each tick', 'bfPlace(pop, BF_AT[tab].place);', 'bfPlace(pop);'],
  ['the page let shrink under it', "  if (!pop.classList.contains('show')) view.style.setProperty('--bf-h', `${view.offsetHeight}px`);\n", ''],
  ['…held at the height it was last held at', "  if (!pop.classList.contains('show')) view.style.setProperty('--bf-h', `${view.offsetHeight}px`);\n  vfTogglePop(pop.id);\n", "  vfTogglePop(pop.id);\n  view.style.setProperty('--bf-h', `${view.offsetHeight}px`);\n"],
  ['claiming, it is set aside', "    if (but !== 'build' && !bfPasses(r, VF_BUILD)) return false;", "    if (but !== 'build' && !VF_CLAIM && !bfPasses(r, VF_BUILD)) return false;"],
  ['Recall\'s chip as markup', '${escapeHtml(name)}</span>${escapeHtml(text)}`\n    + `<span class="x" aria-label="Remove this filter"`\n    + ` data-help="rc.chip.x" onclick="bfClear(', '${escapeHtml(name)}</span>${text}`\n    + `<span class="x" aria-label="Remove this filter"`\n    + ` data-help="rc.chip.x" onclick="bfClear('],
  ['the control\'s words as markup', '  document.getElementById(T.val).textContent = bfControlText(sel);', '  document.getElementById(T.val).innerHTML = bfControlText(sel);'],
  ['Recall not narrowed', "    if (but !== 'build' && !bfPasses(r, VF_BUILD)) return false;", ''],
  ['Recall\'s list counting itself', "         _viewRuns.filter(r => passes(r, 'build') && inFamily(r, fam) && holds(r, VF_ANALYSES)));", '         _viewRuns.filter(r => passes(r) && inFamily(r, fam) && holds(r, VF_ANALYSES)));'],
  ['Recall\'s list counting every kind', "         _viewRuns.filter(r => passes(r, 'build') && inFamily(r, fam) && holds(r, VF_ANALYSES)));", "         _viewRuns.filter(r => passes(r, 'build') && holds(r, VF_ANALYSES)));"],
  ['Recall\'s list blind to the analysis', "         _viewRuns.filter(r => passes(r, 'build') && inFamily(r, fam) && holds(r, VF_ANALYSES)));", "         _viewRuns.filter(r => passes(r, 'build') && inFamily(r, fam)));"],
  ['the other kind\'s values in the search', "  bfSync('rc', _viewRuns.filter(r => inFamily(r, fam)),", "  bfSync('rc', _viewRuns,"],
  ['Analysed by blind to it', "             _viewRuns.filter(r => passes(r, 'by') && inFamily(r, fam) && holds(r, VF_ANALYSES)));", "             _viewRuns.filter(r => passes(r, 'build') && inFamily(r, fam) && holds(r, VF_ANALYSES)));"],
  ['Clear all leaving it', '  VF_BUILD = new Map();\n  vfOwnSync();', '  vfOwnSync();'],
  ['…or clearing Comparisons\' too', '  VF_BUILD = new Map();\n  vfOwnSync();', '  VF_BUILD = new Map(); CF.build = new Map();\n  vfOwnSync();'],
  ['Escape in Comparisons going to Recall\'s control', "  pop.classList.remove('show');\n  document.getElementById(BF_TABS[tab].wrap).focus();", "  pop.classList.remove('show');\n  document.getElementById(BF_TABS.rc.wrap).focus();"],
  ['Comparisons\' search in every stored sample', "  bfSync('cmp', cmpSamples(), others.filter(owned));", "  bfSync('cmp', _viewRuns, others.filter(owned));"],
  ['the custom plot\'s search in what is listed alone', "  bfSync('cmp', famRuns, forBuild);", "  bfSync('cmp', forBuild, forBuild);"],
  ['no chip in Recall', '  bfChips(VF_BUILD).forEach(([key, name, text]) => chips.push(', '  bfChips(new Map()).forEach(([key, name, text]) => chips.push('],
  ['Comparisons not narrowed', '  const rows = ownSortRows(others.filter(r => owned(r) && built(r)),', '  const rows = ownSortRows(others.filter(r => owned(r)),'],
  ['Comparisons\' list counting itself', "  bfSync('cmp', cmpSamples(), others.filter(owned));", "  bfSync('cmp', cmpSamples(), others.filter(r => owned(r) && built(r)));"],
  ['Comparisons\' list blind to Analysed by', "  bfSync('cmp', cmpSamples(), others.filter(owned));", "  bfSync('cmp', cmpSamples(), others);"],
  ['Comparisons\' Analysed by blind to it', '  cmpSyncBy(cmpSamples(), others.filter(built));', '  cmpSyncBy(cmpSamples(), others);'],
  ['no chip in Comparisons', "  bfChips(CF.build).forEach(([key, name, text]) => chips.push([name, text, 'build:' + key]));", ''],
  ['a chip\'s × in Comparisons doing nothing', "  else if (w.startsWith('build:')) CF.build.delete(w.slice(6));\n", ''],
  ['Clear filters leaving it', "by: new Set(), build: new Map(), sort: CF.sort };", 'by: new Set(), build: CF.build, sort: CF.sort };'],
  ['the custom plot not narrowed', '    if (!asked) return;\n    const chips', '    if (!owned) return;\n    const chips'],
  ['the custom plot\'s list counting itself', '    if (owned) forBuild.push(run);', '    if (asked) forBuild.push(run);'],
  ['the custom plot\'s Analysed by blind to it', '    if (built) forBy.push(run);', '    forBy.push(run);'],
  ['the custom plot naming samples not asked for', '      if (asked) offY.push(', '      if (owned) offY.push('],
  ['…against RH cycles too', '{ if (asked) offX.push(name); return; }', '{ if (owned) offX.push(name); return; }'],
  ['no chip on the custom plot', "  bfChips(CF.build).forEach(([key, name, text]) => fchips.push([name, text, 'build:' + key]));", ''],
];
let caught = 0;
quiet = true;
for (const [what, from, to] of MUTANTS) {
  if (PAGE.split(from).length !== 2) { fail++; console.log(`  FAIL break "${what}": its text is on the page ${PAGE.split(from).length - 1} times`); continue; }
  failed = false;
  try { checks(PAGE.replace(from, () => to)); } catch (e) { failed = true; }
  if (failed) caught++; else { fail++; console.log(`  FAIL break not caught: ${what}`); }
}
quiet = false;
pass += caught;
console.log(`${pass} passed, ${fail} failed (${caught} of ${MUTANTS.length} breaks caught)`);
process.exit(fail ? 1 : 0);
