/* Offline harness for the sample details in Recall and Comparisons (app/templates/index.html; December 2026): the cell
   build in brief, in Recall's column and under each name in Comparisons (sdBrief, sdCellHtml, sdLine); the key values the
   window shows, each at its best step, with where and over its steps (sdValues), and how they are written (sdNum); then the
   window itself on a small fake page (page_dom.js), opened from each list, gone through, drawn again as the run list is
   read again, and closed; and what its buttons do (Open the run, Edit in Admin, New analysis from this sample). The page's
   own registry reading (sampleMetrics) works over the server's registry. Then small breaks of them that these checks must
   catch. Every name and number is invented.

   Run:  node scripts/helpers/test_page_details.js */
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { execFileSync } = require('child_process');
const { El } = require('./page_dom.js');

const ROOT = path.join(__dirname, '..', '..');
const PAGE = fs.readFileSync(path.join(ROOT, 'app', 'templates', 'index.html'), 'utf8');
// The registry as /api/view/runs sends it, from the server's own table (which imports nothing of the package).
const REGISTRY = (() => {
  const py = 'import json, runpy, sys\nprint(json.dumps(runpy.run_path(sys.argv[1])["as_json"]()))';
  for (const exe of [process.env.PYTHON, 'python3', 'python'].filter(Boolean)) {
    try { return JSON.parse(execFileSync(exe, ['-B', '-c', py, path.join(ROOT, 'scripts', 'helpers', 'registry.py')], { encoding: 'utf8' })); } catch (e) { /* the next one */ }
  }
  throw new Error('no Python to read scripts/helpers/registry.py with');
})();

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
  const m = page.match(new RegExp(`\\n(?:const|let) ${name} = \\(\\(\\) => \\{[\\s\\S]*?\\n\\}\\)\\(\\);`)) || page.match(new RegExp(`\\n(?:const|let) ${name} = [\\s\\S]*?;(?=\\s*(?://.*)?\\n)`));
  if (!m) throw new Error('no const ' + name);
  return m[0];
}
// What the details listen for on the whole page, as the page has it: a statement on one line.
function lineSrc(page, start) {
  const i = page.indexOf('\n' + start);
  if (i < 0) throw new Error('no line ' + start);
  return page.slice(i + 1, page.indexOf('\n', i + 1));
}
const LISTENERS = ["document.addEventListener('keydown', ev => { if (SD", "if (window.visualViewport) ['resize', 'scroll']", "window.addEventListener('resize', () => { if (SD) sdPlace("];

const CONSTS = ['SB_SIDES', 'SB_GAS', 'SB_BARE', 'SB_ICON_PEN', 'LK_ICON_FILL', 'LK_ICON_CARET', 'LK_MONTHS', 'REG', 'REG_ALIASES', '_regByName', '_regBySource', 'anaOf', 'regAnalysis', 'anaLabel', 'regMetric',
                'regOrder', 'stepWord', 'byAnaOrder', 'byMetricOrder', 'familyName', 'METRIC_DIR', 'COLUMN_ORDER', 'UNTINTED_METRICS', 'FCDUR_LIFETIMES', 'METRIC_ALIASES', 'METRIC_CANON', 'scriptDisplayName',
                'SD_ICON', 'SD_INFO', 'SD_FROM', 'sdRowKey', 'SD_VALUES', 'sdIsTest', 'SD_PLACES'];
const FNS = ['escapeHtml', 'escapeAttr', 'lkValueText', 'lkFieldWords', 'lkAnd', 'lkPerson', 'lkBy', 'lkClaims', 'lkDate', 'lkFormFields', 'lkFamilyOfScript', 'lkMenuScripts', 'sbKey', 'sbBare', 'sbText', 'sbBuildFields',
             'sbEntered', 'sbLoadingEntered', 'sbStoredOf', 'sbUnits', 'sbFromText', 'bfValue', 'runKey', 'regLoad', 'anaFamily', 'metricDir', 'shownValue', 'anaRank', 'metricRank', 'canonMetric', 'unitValues',
             'sampleMetrics', 'blankWhy', 'fmtNum', 'conditionSummary', 'vfCondScope', 'admCbForm', 'rdNewHtml', 'rdToggleNew', 'admBuildOpen', 'adminClose', 'nameColFit', 'nameColDrag',
             'sdBrief', 'sdCellHtml', 'sdLine', 'sdLineHtml', 'sdInfoHtml', 'sdRows', 'sdOpen', 'sdPlace', 'sdDraw', 'sdSync', 'sdStep', 'sdClose', 'sdBackdrop', 'sdKey', 'sdTopHtml', 'sdWho', 'sdReadArea', 'sdAreaText',
             'sdBuildHtml', 'sdEdit', 'sdValues', 'sdTogether', 'sdWhere', 'sdTestValues', 'sdNum', 'sdValuesHtml', 'sdRun', 'rcShowRun'];

// ── invented samples ──
const ALEX = 'alex.kim@example.com', DANA = 'dana.ortiz@example.com', PARK = 'j.park@example.com';
const FORM = (fam, metal) => [{ key: 'geo_area', label: 'Geometric Area (cm²)', type: 'number' }].concat([['membrane', 'Base Membrane'], ['membrane_lot', 'Base Membrane Lot']].map(([key, label]) => ({ key, label, group: 'build' })),
  ['anode', 'cathode'].flatMap(side => [{ key: `${side}_layer`, label: 'Layer', group: 'build' }, { key: `${side}_type`, label: 'Type', group: 'build' },
    { key: side === 'anode' ? 'anode_loading' : 'loading', label: `Catalyst Loading (mg ${side === 'anode' ? metal : 'Pt'}/cm²)`, group: 'build', default: fam === 'fc' && side === 'cathode' ? 0.4 : '' }]));
const DEFS = { 'Fuel Cell Full Analysis': { params: FORM('fc', 'Pt') }, 'FC Durability': { params: FORM('fc', 'Pt') }, 'Electrolyzer Pol Curve': { params: FORM('elx', 'Ir') } };
const C100 = { T_C: 80, RH_pct: 100 }, C50 = { T_C: 80, RH_pct: 50 };
const AN = { anode_layer: 'GDL', anode_type: 'GDL-C230', anode_lot: 'GL-12', anode_tape: 'CT-03', anode_loading: 0.1 };
const CA = { cathode_layer: 'GDE', cathode_type: 'GDE-P40', cathode_lot: 'GE-03', loading: 0.4 };
const unit = (Analysis, step, Conditions, key_values) => ({ Analysis, step, Conditions, key_values });
const run = (name, more) => Object.assign({ bin_id: 'K-' + name, sample_name: name, script: 'Fuel Cell Full Analysis', timestamp: '2026-12-18T10:00:00Z', run_date: '2026-12-17', stand: 'FCTS 2', by: [ALEX], Data: [] }, more);
const built = (values, more) => ({ build: Object.assign({ at: '2026-12-18T10:00:00Z', script: 'FC Durability', values }, more) });
const S1 = run('BX7-S1', Object.assign({ Data: [
  unit('eis', 'b6', C100, { HFR: 0.0482 }), unit('eis', 'c6', C50, { HFR: 0.1163 }),
  unit('polcurve', 'b5', Object.assign({ H2_slpm: 0.5 }, C100), { OCV: 0.947, 'V @ 1 A/cm²': 0.668, 'j @ 0.65 V': 1.13 }), unit('polcurve', 'c5', C50, { OCV: 0.952, 'V @ 1 A/cm²': 0.571, 'j @ 0.65 V': 0.41 }),
  unit('crossover', 'b8', C100, { '|j_xover|': 2.1, 'j_xover corrected': 1.4, R_short: 4200 }), unit('ecsa', 'b9', C100, { 'Average ECSA': 62.1 }), unit('ocv', 'b1') ] },
  built(Object.assign({ membrane: 'BM-15R', membrane_lot: 'ML-04' }, AN, CA))));
const S2 = run('BX7-S2', { by: [], stand: undefined, run_date: undefined, Data: [unit('polcurve', 'b5', C100, { OCV: 0.941 })] });
const S3 = run('BX6-S3', Object.assign({ by: [ALEX, DANA], Data: [unit('polcurve', 'b5', C100, { OCV: 0.93 })] }, built({ membrane: 'BM-12', cathode_layer: 'GDL', loading: 0.25 }, { script: '', admin: true })));
const DEAD = { 'Hours tested': 318.4, 'Hours to death': 301.6, 'RH cycles tested': 1206, 'RH cycles to death': 1142, 'OCV initial': 0.942, 'OCV loss': 13.2, 'OCV decay rate': 412, 'j_xover initial': 2.31, 'j_xover final': 14.8, 'R_short final': 310 };
const D4 = run('BX5-D4', { script: 'FC Durability', Data: [unit('fc_durability', '', {}, DEAD)] });
const E5 = run('EL5-A5', Object.assign({ script: 'Electrolyzer Pol Curve', stand: undefined, by: [], claims: [{ e: PARK }], Data: [
  unit('durability', '', { j_hold_Acm2: 2 }, { 'Degradation rate': 38, V_initial: 1.871, V_final: 1.885, Duration: 356 }),
  unit('elx_polcurve', 'a1', { T_C: 80, P_value: 3, P_unit: 'barg' }, { 'V @ 1 A/cm²': 1.712, 'V @ 2 A/cm²': 1.872, 'ΔV @ 2 A/cm²': 6 }),
  unit('elx_polcurve', 'a2', { T_C: 80, P_value: 3, P_unit: 'barg' }, { 'V @ 1 A/cm²': 1.718, 'V @ 2 A/cm²': 1.884, 'ΔV @ 2 A/cm²': 9 }), unit('elx_eis', 'a1', { T_C: 80 }, { HFR: 0.0924 }) ] },
  built({ membrane: 'BM-50E', anode_layer: 'PTE', anode_type: 'PTE-Ir20', anode_loading: 2, cathode_layer: 'GDE', loading: 0.4 }, { script: 'Electrolyzer Pol Curve' })));
const RUNS = [S1, S2, S3, D4, E5];

let SOURCE = [null, ''];
function load(page, me) {
  if (SOURCE[0] !== page) SOURCE = [page, CONSTS.map(n => constSrc(page, n)).join('\n') + '\n' + FNS.map(n => fnSrc(page, n)).join('\n') + '\n' + LISTENERS.map(l => lineSrc(page, l)).join('\n')];
  const doc = { activeElement: null, scrolled: [], heard: {} };
  doc.addEventListener = (type, fn, capture) => { doc.heard[type] = [fn, capture]; };
  const E = (tag, attrs, kids) => { const e = new El(doc, tag, attrs); (kids || []).forEach(k => e.appendChild(k)); return e; };
  doc.root = E('html'); doc.body = E('body'); doc.root.appendChild(doc.body);
  doc.createElement = t => new El(doc, t);
  doc.getElementById = id => doc.root.querySelector('#' + id);
  doc.querySelector = s => doc.root.querySelector(s);
  doc.querySelectorAll = s => doc.root.querySelectorAll(s);
  const veil = page.match(/<div class="sd-veil" id="sdVeil"[^>]*><\/div>/)[0];
  doc.body.innerHTML = '<div class="shell"><table id="viewRunsHost"></table><div id="cmpCurves"></div><div id="cmpPick"></div><select id="sel"></select><div class="vf-pop" id="aList"></div><span class="rd-new" id="aMenu"></span></div>' + veil
    + '<div class="adm-veil show" id="admGate"></div><div class="adm-veil" id="admModal"><span id="admFoot"></span></div>';
  doc.getElementById('sel').options = Object.keys(DEFS).map(value => ({ value }));
  const src = `
    var LOG = [], LK_ME = this.me, _viewPeople = { '${ALEX}': 'Alex Kim', '${DANA}': 'Dana Ortiz', '${PARK}': 'J. Park' }, _viewRuns = [], scriptDefs = this.defs, VF_COND = {}, VF_CLAIM = false, SD = null;
    const SCRIPT_LABELS = { 'Fuel Cell Full Analysis': 'Fuel Cell Performance Analysis', 'FC Durability': 'Fuel Cell Durability' };
    var SETTINGS = {}, ADM_CODE = null, ADM_SAMPLES = [], ADM_PANE = 2, ADM_CB_WANT = null, ADM_DD_WANT = null, ADM_HELD = null, ADM_STATE = {}, ADM_PICKS = {}, LISTED = null, REFRESH = null;
    var VF_STEP_POP_FOR = 'polcurve', FAMILY = '', TIMERS = [], window = this.win, _nameCtx = null;
    const vfFamily = () => FAMILY, setTimeout = (fn, ms) => { TIMERS.push([fn, ms]); };
    const NAME_COL_MIN = 120, NAME_COL_FIT = 250, NAME_COL_MAX = 0.6, roomSet = (k, w) => LOG.push(['room', k, w]), getComputedStyle = el => ({ fontStyle: 'normal', fontWeight: '400', fontSize: el.classList.contains('bld-line') ? '10px' : '20px', fontFamily: 'F' });
    const colDrag = (grip, ev, move, done) => { DRAG = [move, done]; }; let DRAG = null;
    const cssEscape = s => s, scriptFamily = s => (/^Electrolyzer/.test(s) ? 'elx' : ''), runFamilies = r => new Set((r.Data || []).map(d => anaFamily(d.Analysis)).concat(r.Data.length ? [] : ['fc']));
    // The values' headings are of no size here: a letter is half its font's size wide.
    const canvas = { getContext: () => ({ font: '', measureText(t) { return { width: t.length * parseFloat(this.font.split(' ').find(x => /px$/.test(x))) / 2 }; } }) };
    document.createElement = (make => t => (t === 'canvas' ? canvas : make(t)))(document.createElement);
    function lkSettings(key, script) { LOG.push(['settings', key, script]); const s = SETTINGS[key]; return s === 'fails' ? Promise.reject(new Error('out of reach')) : Promise.resolve(s).then(v => ({ fields: { geo_area: v || { status: 'not_recorded' } } })); }
    function downloadXlsx(key) { LOG.push(['xlsx', key]); }
    function switchTab(t) { LOG.push(['tab', t]); }
    function openRunDetail(key) { LOG.push(['open', key]); }
    function relist(what) { LOG.push([what]); if (LISTED && LISTED.until === what) LISTED.draw(); }
    function clearAllFilters() { relist('clear'); } function vfSetFamily(f) { FAMILY = f; relist('family ' + f); } function vfSetClaim(on) { VF_CLAIM = on; relist('claim'); }
    function lkStartFrom(key, script) { LOG.push(['start', key, script]); }
    // Admin: its list read again by adminRefresh, once REFRESH answers; its tab drawn with the sample asked for ticked.
    async function adminRefresh() { LOG.push(['refresh']); const got = await REFRESH; if (got) ADM_SAMPLES = got; }
    function admPane(i) { const want = ADM_CB_WANT && ADM_SAMPLES.find(r => r.key === ADM_CB_WANT.key); LOG.push(['pane', i, want ? want.key : null]);
      ADM_CB_WANT = null; ADM_STATE = { pane: i, cb: {} }; ADM_PICKS = { admCbList: new Set(want ? [want.key] : []) }; document.getElementById('admFoot').textContent = 'as it is'; }
    function admPickAgain(host, rows) { LOG.push(['list', host, rows]); } const admCbRows = () => ADM_SAMPLES.map(r => r.key);
    function adminOpenGate() { LOG.push(['gate', ADM_PANE, ADM_CB_WANT]); if (ADM_CODE) { document.getElementById('admModal').classList.add('show'); admPane(ADM_PANE); } }
    ${SOURCE[1]}
    regLoad(this.registry, { elx_nyquist: 'elx_eis' });
    this.out = { ${FNS.join(', ')}, log: () => { const l = LOG; LOG = []; return l; }, sd: () => SD, pane: () => [ADM_PANE, ADM_CB_WANT], popFor: () => VF_STEP_POP_FOR, drag: () => DRAG,
      timers: () => { const t = TIMERS; TIMERS = []; return t; }, admin: o => { if ('refresh' in o) REFRESH = o.refresh; if ('held' in o) ADM_HELD = o.held; if ('tick' in o) ADM_PICKS.admCbList.add(o.tick); if ('pane' in o) admPane(o.pane); },
      set: o => { if ('runs' in o) _viewRuns = o.runs; if ('cond' in o) VF_COND = o.cond; if ('settings' in o) SETTINGS = o.settings; if ('code' in o) ADM_CODE = o.code; if ('samples' in o) ADM_SAMPLES = o.samples;
                  if ('pane' in o) { ADM_PANE = o.pane; ADM_CB_WANT = null; } if ('claim' in o) VF_CLAIM = o.claim; if ('listed' in o) LISTED = o.listed; if ('defs' in o) scriptDefs = o.defs; if ('family' in o) FAMILY = o.family; },
      // What the veil itself listens for, as the page's markup has it.
      fire: (type, event) => { eval(document.getElementById('sdVeil').getAttribute('on' + type)); },
      // A button pressed: the focus on it, and what the page has it do.
      press: el => { el.focus(); Function('event', el.getAttribute('onclick')).call(el, { target: el, stopPropagation() {} }); } };`;
  // The screen: `vv`, what of the page shows on it (visualViewport); window.innerWidth is how wide the page is laid out.
  const vv = { width: 1425, height: 900, offsetLeft: 0, offsetTop: 0, scale: 1, on: {}, addEventListener(t, fn) { this.on[t] = fn; } };
  const ctx = { document: doc, me, defs: DEFS, registry: REGISTRY, win: { visualViewport: vv, innerWidth: 1440, on: {}, addEventListener(t, fn) { this.on[t] = fn; } } };
  vm.runInNewContext(src, ctx);
  const G = ctx.out;
  G.doc = doc;
  G.win = ctx.win;
  G.el = id => doc.getElementById(id);
  // The three lists behind the window, a row for each sample, as the page draws them; in the legend, a statistical curve's
  // group before them, and after them that of a sample no longer stored, whose curves the custom plot keeps.
  G.lists = (recall, pick, legend) => {
    G.el('viewRunsHost').innerHTML = (recall || []).map(r => `<tr class="run-row" data-job="${r.bin_id}"><td class="sample-cell" id="at-${r.bin_id}"></td><td>${G.sdCellHtml(r)}</td></tr>`).join('');
    G.el('cmpPick').innerHTML = (pick || []).map(r => `<div class="cmp-prow" data-key="${r.bin_id}">${G.sdInfoHtml('cmp', r)}${G.sdLineHtml(r)}</div>`).join('');
    G.el('cmpCurves').innerHTML = '<div class="cmp-grp stat"><div class="cmp-grphead"></div></div>' + (legend || []).map(r => `<div class="cmp-grp" data-cmpkey="${r.bin_id}">${G.sdInfoHtml('leg', r)}${G.sdLineHtml(r, true)}</div>`).join('') + '<div class="cmp-grp" data-cmpkey="K-gone"></div>';
  };
  G.settle = async () => { for (let i = 0; i < 2; i++) { G.timers().forEach(([fn]) => fn()); await new Promise(r => setImmediate(r)); } };
  return G;
}
const plain = el => (el ? el.textContent.replace(/\s+/g, ' ').trim() : null);

async function checks(page) {
  const ME = { email: ALEX, name: 'Alex Kim' };
  let G = load(page, ME);

  // ── the build in brief ──
  const brief = values => run('X', built(values));
  eq('a side is its type and loading, the membrane with its lot', G.sdBrief(S1), { membrane: 'BM-15R', lot: 'ML-04', anode: 'GDL-C230, 0.1', cathode: 'GDE-P40, 0.4' });
  eq('no type: its layer; no loading: the type alone', [G.sdBrief(brief({ membrane: 'BM-1', anode_layer: 'GDL', anode_lot: 'GL-1', cathode_type: 'GDE-P40' })).anode, G.sdBrief(brief({ membrane: 'BM-1', cathode_type: 'GDE-P40' })).cathode], ['GDL', 'GDE-P40']);
  eq('no build stored', [G.sdBrief(S2), G.sdLine(S2), G.sdLineHtml(S2)], [null, 'No cell build stored', '<span class="bld-line none" title="No cell build stored">No cell build stored</span>']);
  eq('in a line', [G.sdLine(S1), G.sdLine(S1, true)], ['BM-15R · anode GDL-C230, 0.1 · cathode GDE-P40, 0.4', 'BM-15R · anode GDL-C230, 0.1 · cathode GDE-P40, 0.4 mg/cm²']);
  eq('…what isn\'t stored left out, the unit only after a loading', [brief({ membrane_lot: 'ML-9', anode_type: 'GDL-A' }), brief({ cathode_type: 'GDE-B', loading: 0.2 }), brief({ membrane: 'BM-1', anode_type: 'A', anode_loading: 0.1, cathode_type: 'B' })].map(r => G.sdLine(r, true)),
     ['membrane lot ML-9 · anode GDL-A', 'cathode GDE-B, 0.2 mg/cm²', 'BM-1 · anode A, 0.1 · cathode B']);
  const cell = r => { const d = new El(G.doc, 'td'); d.innerHTML = G.sdCellHtml(r); return d; };
  eq('Recall\'s cell: the membrane and lot over the sides, and Details', [cell(S1).querySelector('.bld-t').children.map(plain), plain(cell(S1).querySelector('.sd-open')), cell(S1).querySelector('.sd-open').getAttribute('aria-label')],
     [['BM-15R lot ML-04', 'GDL-C230, 0.1 | GDE-P40, 0.4'], 'Details', 'Sample details, BX7-S1']);
  eq('…the whole of it on hovering, its lot too, for one cut short', [cell(S1), cell(S2)].map(c => c.querySelector('.bld-t').getAttribute('title')), ['BM-15R lot ML-04 · anode GDL-C230, 0.1 · cathode GDE-P40, 0.4 mg/cm²', null]);
  eq('…with none stored', [plain(cell(S2).querySelector('.bld-t')), plain(cell(S2).querySelector('.sd-open'))], ['None stored', 'Details']);
  eq('…in part', [brief({ membrane_lot: 'ML-9', anode_type: 'A' }), brief({ cathode_type: 'B' }), brief({ membrane: 'BM-1' })].map(r => cell(r).querySelector('.bld-t').children.map(plain)),
     [['Membrane lot ML-9', 'A | —'], ['Membrane not recorded', '— | B'], ['BM-1']]);
  const nasty = '<img src=x>"\'&';
  const N = run(nasty, built({ membrane: nasty, anode_type: nasty }));
  eq('names and values are text, never markup', [cell(N).querySelectorAll('img').length, plain(cell(N).querySelector('.bld-1')), cell(N).querySelector('.sd-open').dataset.k], [0, nasty, 'K-' + nasty]);
  ok('Details doesn\'t open the row it is in', /data-help="rc\.details" onclick="event\.stopPropagation\(\); sdOpen\('rc', this\.dataset\.k\)"/.test(G.sdCellHtml(S1)));
  eq('the ⓘ, an icon, named for its sample', ['leg', 'cmp'].map(f => { const d = new El(G.doc, 'div'); d.innerHTML = G.sdInfoHtml(f, S1); return d.querySelector('button').getAttribute('aria-label'); }), ['Sample details, BX7-S1', 'Sample details, BX7-S1']);
  ok('…and it says which list it is in', G.sdInfoHtml('leg', S1).includes(`onclick="sdOpen('leg', this.dataset.k)"`) && G.sdInfoHtml('cmp', S1).includes(`onclick="sdOpen('cmp', this.dataset.k)"`));

  // ── the key values ──
  const say = r => G.sdValues(r).map(x => [x.a, x.name, x.e && (x.e.censored ? '≥' : '') + +x.e.value.toPrecision(12), x.where, x.over]);
  eq('each analysis in the registry\'s order, each value at its best step, with where and over its steps', say(S1), [
    ['polcurve', 'V @ 1 A/cm²', '0.668', 'b5 · 80 °C · 100 % RH', [0.571, 0.668]], ['polcurve', 'j @ 0.65 V', '1.13', 'b5 · 80 °C · 100 % RH', [0.41, 1.13]], ['polcurve', 'OCV', '0.952', 'c5 · 80 °C · 50 % RH', [0.947, 0.952]],
    ['eis', 'HFR', '48.2', 'b6 · 80 °C · 100 % RH', [48.2, 116.3]], ['crossover', '|j_xover|', '2.1', 'b8 · 80 °C · 100 % RH', null], ['crossover', 'R_short', '4200', 'b8 · 80 °C · 100 % RH', null], ['ecsa', 'Average ECSA', '62.1', 'b9 · 80 °C · 100 % RH', null]]);
  eq('an electrolyzer: the lowest voltage, its cells, then the test it ran', say(E5), [
    ['elx_polcurve', 'V @ 1 A/cm²', '1.712', 'a1 · 80 °C · 3 barg', [1.712, 1.718]], ['elx_polcurve', 'V @ 2 A/cm²', '1.872', 'a1 · 80 °C · 3 barg', [1.872, 1.884]], ['elx_polcurve', 'ΔV @ 2 A/cm²', '6', 'a1 · first to last cycle', [6, 9]],
    ['elx_eis', 'HFR', '92.4', 'a1 · 80 °C', null], ['durability', 'Degradation rate', '38', 'over 356 h', undefined], ['durability', 'Voltage at the end', '1.885', '1.871 at the start', undefined]]);
  const dur = kv => say(run('D', { Data: [unit('fc_durability', '', {}, kv)] })).map(x => x.slice(1, 4));
  eq('a durability test: read as one, start to end', dur(DEAD), [['Hours to death', '301.6', 'of 318.4 h tested'], ['RH cycles to death', '1142', 'of 1,206 tested'], ['OCV at the start', '0.942', '13.2 % lost by the end'],
     ['OCV decay rate', '412', ''], ['|j_xover|', '14.8', 'at the end, 2.31 at the start'], ['R_short', '310', 'at the end']]);
  eq('…still alive: at least its hours tested', dur({ 'Hours tested': 412, 'RH cycles tested': 1560 }), [['Hours to death', '≥412', 'still alive when last analysed'], ['RH cycles to death', '≥1560', '']]);
  eq('…with only what it started at, or a gain', dur({ 'Hours tested': 52, 'OCV initial': 0.95, 'OCV loss': -0.31, 'j_xover initial': 1.94 }).slice(1), [['OCV at the start', '0.95', '0.31 % gained by the end'], ['|j_xover|', '1.94', 'at the start']]);
  eq('…an electrolyzer\'s with no end voltage', say(run('D', { Data: [unit('durability', '', {}, { 'Degradation rate': 3, V_initial: 1.8 })] })).map(x => x.slice(1, 4)), [['Degradation rate', '3', ''], ['Voltage at the start', '1.8', '']]);
  const act = run('A', { Data: [unit('activation', 'a1', C100, { j_max: 1.62, 'V @ j_max': 0.402, Duration: 95 }), unit('activation', 'b1', C50, { j_max: 1.81, 'V @ j_max': 0.351, Duration: 140 }), unit('cleaning', 'c2', C100, { 'Final ECSA': 48.25, 'Cycles run': 50 })] });
  eq('a break-in: V at the j_max shown, its steps\' time together; a cleaning that never settled says so', say(act), [['activation', 'j_max', '1.81', 'b1 · 80 °C · 50 % RH', [1.62, 1.81]], ['activation', 'V @ j_max', '0.351', 'b1 · 80 °C · 50 % RH', [0.351, 0.402]],
     ['activation', 'Duration', '235', 'a1 and b1 together', null], ['cleaning', 'Final ECSA', '48.25', 'c2 · 80 °C · 100 % RH', null], ['cleaning', 'Cycles to converge', null, 'Not reached in 50 cycles', undefined]]);
  eq('an old electrolyzer plot\'s own name, by the analysis it belongs to', say(run('O', { Data: [unit('elx_nyquist', 'a3', {}, { HFR: 0.09, R_ct: 0.2 })] })), [['elx_nyquist', 'HFR', '90', 'a3', null]]);
  eq('a value two of its analyses have: each over its own steps', say(run('O', { Data: [unit('polcurve', 'b5', {}, { OCV: 0.94 }), unit('polcurve', 'c5', {}, { OCV: 0.93 }), unit('new', 'd1', {}, { OCV: 0.5 })] })).map(x => [x[0], x[4]]), [['polcurve', [0.93, 0.94]], ['new', null]]);
  eq('…its steps\' time together: three of them, and some with no name', [['a1', 'b1', 'c1'], ['', 'b1'], ['', '']].map(steps => say(run('A', { Data: steps.map(s => unit('activation', s, C100, { Duration: 60 })) })).map(x => x[3])), [['a1, b1 and c1 together'], ['b1 and an unnamed step together'], ['2 unnamed steps together']]);
  eq('with none of the values it lists: its first three in the order of Recall\'s columns, for steps and for whole tests', [unit('cleaning', 'c1', C100, { 'DL reduction': 12 }), unit('polcurve', 'b5', C100, { 'j @ 0.4 V': 1.9, 'j @ 0.5 V': 1.7, 'j @ 0.7 V': 0.6, 'j @ 0.6 V': 1.2 }),
     unit('durability', '', {}, { HFR_final: 110, HFR_initial: 90 })].map(u => say(run('O', { Data: [u] })).map(x => [x[1], x[2]])), [[['DL reduction', '12']], [['j @ 0.4 V', '1.9'], ['j @ 0.5 V', '1.7'], ['j @ 0.6 V', '1.2']], [['HFR_initial', '90'], ['HFR_final', '110']]]);
  eq('…of those Recall has columns for: an old fit\'s aren\'t', say(run('O', { Data: [unit('elx_polcurve', 'a1', {}, { ASR_total: 37.5, E_rev: 1.18 })] })), []);
  eq('an analysis with no list of its own: its first three values', say(run('O', { Data: [unit('new', 's1', {}, { d: 4, b: 2, c: 3, a: 1 })] })).map(x => x[1]), ['a', 'b', 'c']);
  eq('nothing with a value', say(run('O', { Data: [unit('ocv', 'b1')] })), []);
  const table = r => { const d = new El(G.doc, 'div'); d.innerHTML = G.sdValuesHtml(r); return d; };
  const cols = d => d.querySelectorAll('thead th').map(plain), body = d => d.querySelectorAll('tbody tr').map(tr => tr.children.map(plain));
  eq('the table: best, where, over its steps', [plain(table(S1).querySelector('.sd-note')), cols(table(S1)), body(table(S1)).slice(2, 5)],
     ['Each at its best step, as in Recall’s columns', ['Key value', 'Best', 'Where', 'Over its steps'], [['OCV', '0.952 V', 'c5 · 80 °C · 50 % RH', '0.947 – 0.952'], ['E HFR'.replace(' ', ''), '48.2 mΩ·cm²', 'b6 · 80 °C · 100 % RH', '48.2 – 116.3'], ['X|j_xover|', '2.10 mA/cm²', 'b8 · 80 °C · 100 % RH', '']]]);
  eq('…each value in full on hovering', table(S1).querySelectorAll('.sd-v').slice(0, 4).map(v => v.getAttribute('title')).concat(table(act).querySelectorAll('.sd-v')[4].getAttribute('title')), ['0.668 V', '1.13 A/cm²', '0.952 V', '48.2 mΩ·cm²', '']);
  eq('…its letter on an analysis\'s first value, tinted for an electrolyzer\'s', [table(S1).querySelectorAll('.adot').map(a => [plain(a), a.getAttribute('aria-label')]).filter(x => x[0]), table(E5).querySelectorAll('.adot.elx').map(plain)],
     [[['P', 'Polarization curve'], ['E', 'EIS'], ['X', 'H₂ crossover'], ['A', 'ECSA']], ['P', 'Z', 'D']]);
  eq('…for an electrolyzer, its cells', [plain(table(E5).querySelector('.sd-note')), cols(table(E5))[3], body(table(E5))[2]], ['Each at its best cell, as in Recall’s columns', 'Over its cells', ['ΔV @ 2 A/cm²', '+6 mV', 'a1 · first to last cycle', '+6 – +9']]);
  eq('…for a whole test, no steps', [plain(table(D4).querySelector('.sd-note')), cols(table(D4)), body(table(D4))[0]], ['The whole test', ['Key value', 'Value', ''], ['FHours to death', '301.6 h', 'of 318.4 h tested']]);
  eq('…one step for each: no range to show', cols(table(S2)), ['Key value', 'Best', 'Where']);
  eq('…none stored', plain(table(run('O', {}))), 'HighlightsNone of its analyses has a key value stored.');
  eq('…a sample still alive', body(table(run('D', { Data: [unit('fc_durability', '', {}, { 'Hours tested': 412 })] })))[0][1], '≥ 412 h');
  G.set({ cond: { polcurve: { RH_pct: new Set(['50']) } } });
  eq('Recall\'s columns narrowed to a condition: still over every step, and it says so', [plain(table(S1).querySelector('.sd-note')), body(table(S1))[0].slice(1)], ['Each at its best step, whatever its conditions', ['0.668 V', 'b5 · 80 °C · 100 % RH', '0.571 – 0.668']]);
  G.set({ cond: {} });
  eq('two steps that read the same: once', body(table(run('O', { Data: [unit('polcurve', 'b5', {}, { OCV: 0.9501 }), unit('polcurve', 'c5', {}, { OCV: 0.9502 })] })))[0][3], '0.950');
  eq('how values are written', [[0.6682, 'V'], [1.134, 'A/cm²'], [0.0341, 'A/cm²'], [48.24, 'mΩ·cm²'], [2.1, 'mA/cm²'], [14.82, 'mA/cm²'], [4200, 'Ω·cm²'], [62.13, 'm²/g'], [412.4, 'μV/h'], [3.24, 'μV/h'], [301.62, 'h'], [412, 'h'], [1142, 'cycles'], [3, 'cycles'], [95.4, 'min'], [0, 'V'],
     [-3.1, 'μV/h'], [1234.5678, 'odd']].map(([v, u]) => G.sdNum(v, u)), ['0.668', '1.13', '0.034', '48.2', '2.10', '14.8', '4,200', '62.1', '412', '3.2', '301.6', '412', '1,142', '3', '95', '0.000', '−3.1', '1,234.568']);
  eq('…a change with its sign', [[6, 'mV'], [6.24, 'mV'], [-2, 'mV'], [0, 'mV']].map(([v, u]) => G.sdNum(v, u, true)), ['+6', '+6.2', '−2', '0']);

  // ── the window ──
  const win = () => G.doc.querySelector('#sdVeil .sd-win'), shown = () => G.el('sdVeil').classList.contains('show');
  const LISTS = { rc: '#viewRunsHost .sd-open', cmp: '#cmpPick .sd-open', leg: '#cmpCurves .sd-open' };
  const open = async (from, key) => { G.press(G.doc.querySelectorAll(LISTS[from]).find(b => b.dataset.k === key)); await G.settle(); };
  const button = help => win().querySelector(`[data-help="${help}"]`);
  G.set({ runs: RUNS, settings: { [S1.bin_id]: { status: 'run', value: '25' }, [S3.bin_id]: { status: 'disagree', values: [5, 25] }, [D4.bin_id]: 'fails', [E5.bin_id]: { status: 'results', value: 5 } } });
  G.lists([S1, S2, D4], [S3, S1], [E5, S1, S2]);
  G.el('aList').classList.add('show'); G.el('aMenu').classList.add('open');
  await open('rc', S1.bin_id);
  const facts = () => win().querySelectorAll('.sd-facts > div').map(d => d.children.map(plain).join(': '));
  eq('open: over the page, which is out of reach and doesn\'t scroll, the focus in it', [shown(), G.doc.querySelector('.shell').inert, G.doc.body.style.overflow, G.doc.activeElement === win()], [true, true, 'hidden', true]);
  eq('whose', [plain(G.el('sdName')), win().querySelectorAll('.sd-fam').map(plain), win().getAttribute('aria-labelledby')], ['BX7-S1', ['Fuel cell'], 'sdName']);
  eq('a dialog over the page, its icons named', [win().getAttribute('role'), win().getAttribute('aria-modal'), win().querySelectorAll('.sd-ic').map(b => b.getAttribute('aria-label'))], ['dialog', 'true', ['Previous sample in the list', 'Next sample in the list', 'Close']]);
  eq('the filter\'s list and the menu left open are closed', [G.el('aList').classList.contains('show'), G.el('aMenu').classList.contains('open'), G.popFor()], [false, false, null]);
  eq('its details, the area with them once it is read', facts(), ['Stand: FCTS 2', 'Geometric area: 25 cm²', 'Run date: 17 Dec 2026', 'Analysed by: You', 'Last analysis: Fuel Cell Performance Analysis, 18 Dec 2026']);
  eq('…read by a form of its own script', G.log(), [['settings', S1.bin_id, 'Fuel Cell Full Analysis']]);
  const rows = () => win().querySelectorAll('.sd-bt tr').map(tr => tr.children.map(plain));
  eq('its build, as the form\'s table has it', rows(), [['Membrane', 'BM-15R'], ['Membrane lot', 'ML-04'], ['', 'AnodeH₂', 'Cathodeair'], ['Layer', 'GDL', 'GDE'], ['Type', 'GDL-C230', 'GDE-P40'], ['Lot', 'GL-12', 'GE-03'],
     ['Catalyst tape', 'CT-03', 'None with a GDE'], ['Tape lot', 'Not recorded', '—'], ['Loading', '0.1 mg Pt/cm²', '0.4 mg Pt/cm²']]);
  eq('…from what, and a way to edit it', [plain(win().querySelector('.sd-from')), plain(button('rc.sd.edit'))], ['From its Fuel Cell Durability run of 18 Dec 2026', 'Edit in Admin']);
  const foot = () => win().querySelector('.sd-foot').children.map(b => plain(b.tagName === 'BUTTON' ? b : b.querySelector('button')));
  eq('its buttons, in Recall', [foot(), button('rc.sd.run').dataset.name], [['Open the run', 'New analysis from this sample', 'Download xlsx'], 'Open the run']);
  eq('where it is in the list', [plain(win().querySelector('.sd-at')), win().querySelector('.sd-nav').hidden], ['1 of 3', false]);

  // through the list
  const next = button('rc.sd.next'), back = button('rc.sd.prev');
  win().querySelector('.sd-body').scrollTop = 90;
  G.press(next); await G.settle();
  eq('›: the next in the list, from its top, the focus left on the button', [plain(G.el('sdName')), plain(win().querySelector('.sd-at')), win().querySelector('.sd-body').scrollTop, G.doc.activeElement === next], ['BX7-S2', '2 of 3', 0, true]);
  eq('…said to a screen reader', [win().querySelector('.sd-said').getAttribute('role'), plain(win().querySelector('.sd-said'))], ['status', 'BX7-S2, 2 of 3']);
  eq('one with no stand, no date in its name, no one recorded, no area', facts(), ['Stand: Not recorded', 'Geometric area: Not recorded', 'Analysed by: Not recorded', 'Last analysis: Fuel Cell Performance Analysis, 18 Dec 2026']);
  eq('…and no build: a way to add it', [plain(win().querySelector('.sd-build')), button('rc.sd.edit').dataset.name], ['Cell buildNo cell build stored None of its runs recorded one.Add it in Admin', 'Add it in Admin']);
  G.press(next); await G.settle();
  eq('…an area that can\'t be read says so', [plain(G.el('sdName')), facts()[1]], ['BX5-D4', 'Geometric area: couldn’t be read']);
  G.press(next);
  eq('past the last, the first', plain(G.el('sdName')), 'BX7-S1');
  G.press(back);
  eq('…and back', plain(G.el('sdName')), 'BX5-D4');
  G.press(button('ui.close'));
  eq('closed: gone, the page back in reach, on the button of the sample it was on', [shown(), G.el('sdVeil').innerHTML, G.doc.querySelector('.shell').inert, G.doc.body.style.overflow, G.sd(), G.doc.activeElement.dataset.k], [false, '', false, '', null, D4.bin_id]);
  G.sdClose();
  eq('…closed again: nothing', G.doc.activeElement.dataset.k, D4.bin_id);

  // from Comparisons
  G.log();
  await open('leg', E5.bin_id);
  eq('from the legend: its samples, not the statistical curve above them nor what is left of one no longer stored', [plain(win().querySelector('.sd-at')), foot()[0], button('rc.sd.run').dataset.name], ['1 of 3', 'Open in Recall', 'Open in Recall']);
  eq('an electrolyzer: no stand, claimed, its kind', [win().querySelectorAll('.sd-fam').map(f => [plain(f), f.classList.contains('elx')]), facts()], [[['Electrolyzer', true]], ['Geometric area: 5 cm²', 'Run date: 17 Dec 2026', 'Analysed by: J. Park · claimed', 'Last analysis: Electrolyzer Pol Curve, 18 Dec 2026']]);
  eq('…its gases, iridium on its anode, a side with only a layer and a loading', rows().slice(2), [['', 'AnodeO₂', 'CathodeH₂'], ['Layer', 'PTE', 'GDE'], ['Type', 'PTE-Ir20', 'Not recorded'], ['Lot', 'Not recorded', 'Not recorded'], ['Catalyst tape', 'None with a PTE', 'None with a GDE'],
     ['Tape lot', '—', '—'], ['Loading', '2 mg Ir/cm²', '0.4 mg Pt/cm²']]);
  G.press(button('rc.sd.prev')); G.press(button('rc.sd.next')); G.press(button('rc.sd.prev'));
  eq('…round from its first to its last, and back', [plain(G.el('sdName')), plain(win().querySelector('.sd-at'))], ['BX7-S2', '3 of 3']);
  G.press(button('rc.sd.next')); await G.settle();
  G.sdClose();
  eq('closed: on its ⓘ in the legend', [G.doc.activeElement.dataset.k, G.doc.activeElement.closest('#cmpCurves') !== null], [E5.bin_id, true]);
  await open('cmp', S3.bin_id);
  eq('from the list to add: its own order; an Admin build; two who analysed it, the latest first; two areas', [plain(win().querySelector('.sd-at')), plain(win().querySelector('.sd-from')), facts()[3], facts()[1]],
     ['1 of 2', 'From an Admin edit of 18 Dec 2026', 'Analysed by: Dana Ortiz and you', 'Geometric area: 5 or 25 cm²']);
  G.sdClose(); G.lists([S1], [], []);
  await open('rc', S1.bin_id);
  eq('the only one listed: nowhere to go', win().querySelector('.sd-nav').hidden, true);
  G.lists([S2, S3], [], []); G.sdSync();
  eq('no longer listed behind it: nowhere either, but it stays', [win().querySelector('.sd-nav').hidden, plain(G.el('sdName'))], [true, 'BX7-S1']);
  G.sdClose();
  eq('…and closing leaves the focus be', G.doc.activeElement.dataset ? G.doc.activeElement.dataset.k : undefined, undefined);
  const MIX = run('MX-1', Object.assign({ Data: S2.Data.concat(E5.Data) }, built({ membrane: 'BM-1', anode_layer: 'PTL', anode_loading: 1 }))), MIX2 = Object.assign({}, MIX, built({ membrane: 'BM-1', anode_layer: 'GDL' }));
  G.set({ runs: [MIX, MIX2] });
  const kinds = []; for (const r of [MIX, MIX2]) { G.set({ runs: [r] }); G.lists([r], [], []); await open('rc', r.bin_id); kinds.push([win().querySelectorAll('.sd-fam').map(plain), win().querySelectorAll('.sb-gas').map(plain), rows()[8][1]]); G.sdClose(); }
  eq('one with both kinds of analysis: both named, its gases and metals by its anode\'s layer', kinds, [[['Fuel cell', 'Electrolyzer'], ['O₂', 'H₂'], '1 mg Ir/cm²'], [['Fuel cell', 'Electrolyzer'], ['H₂', 'air'], 'Not recorded']]);
  const X = '<b>"\'&`<img src=x>', BAD = Object.assign(run(X, built(Object.fromEntries(['membrane', 'membrane_lot', 'anode_layer', 'anode_type', 'anode_lot', 'anode_tape', 'anode_tape_lot', 'anode_loading', 'cathode_layer', 'cathode_type', 'cathode_lot', 'loading'].map(k => [k, X])), { script: X })),
    { bin_id: 'K-bad', script: X, stand: X, by: [X], claims: [{ e: X + '2' }], Data: [unit('polcurve', X, { T_C: X, RH_pct: X }, { OCV: 0.94 }), unit(X, X, {}, { [X]: 1 })] });
  G.set({ runs: [BAD], settings: { [BAD.bin_id]: { status: 'run', value: X } } }); G.lists([BAD], [BAD], [BAD]);
  await open('rc', BAD.bin_id);
  const marks = el => el.querySelectorAll('b, img').length, times = (el, t) => plain(el).split(t).length - 1;
  eq('names, stands, people, lots, steps, scripts, values and areas are text everywhere, never markup', [marks(G.doc.root), times(win(), X), times(G.el('viewRunsHost'), X), times(G.el('cmpPick'), X), times(G.el('cmpCurves'), X)], [0, 24, 6, 5, 5]);
  G.sdClose(); G.set({ runs: RUNS });
  eq('who, in words', [[ALEX], [PARK, DANA, ALEX], []].map(by => G.sdWho({ by, claims: [{ e: PARK }] }, ME, { [ALEX]: 'Alex Kim', [DANA]: 'Dana Ortiz', [PARK]: 'J. Park' })), ['You; claimed by J. Park', 'You, Dana Ortiz and J. Park', 'J. Park · claimed']);
  eq('…claimed by me on top of another\'s', G.sdWho({ by: [DANA], claims: [{ e: ALEX }] }, ME, { [DANA]: 'Dana Ortiz' }), 'Dana Ortiz; claimed by you');

  // the run list read again
  G.lists([S1, S2, D4], [], []);
  await open('rc', S1.bin_id);
  const h2 = G.el('sdName'), edit = button('rc.sd.edit');
  edit.focus(); G.log();
  G.sdSync(); await G.settle();
  eq('nothing of it changed: left as it is, a menu or a selection in it with it', [G.el('sdName') === h2, G.log()], [true, []]);
  const S1b = Object.assign({}, S1, built({ membrane: 'BM-99' }, { admin: true, at: '2026-12-22T10:00:00Z' }));
  G.set({ runs: [S1b, S2, D4] }); G.sdSync(); await G.settle();
  eq('its build edited meanwhile: drawn again, the focus on the same button', [rows()[0], plain(win().querySelector('.sd-from')), G.doc.activeElement.dataset.help, G.doc.activeElement !== edit], [['Membrane', 'BM-99'], 'From an Admin edit of 22 Dec 2026', 'rc.sd.edit', true]);
  const S1c = Object.assign({}, S1b); delete S1c.build;
  win().querySelector('.sd-foot button').focus(); G.set({ runs: [S1c, S2, D4] }); G.sdSync();
  eq('…wherever it was', G.doc.activeElement.dataset.help, 'rc.sd.run');
  G.press(button('rc.rd.new'));
  G.set({ runs: [S1, S2, D4] }); G.sdSync();
  eq('…in its menu: on the menu\'s button, the menu closed', [G.doc.activeElement.dataset.help, G.el('sdNew').classList.contains('open')], ['rc.rd.new', false]);
  button('rc.sd.next').focus(); G.lists([S1], [], []); G.sdSync();
  eq('…on ‹ or ›, with nowhere to go now: on the window, which hears Escape', [win().querySelector('.sd-nav').hidden, G.doc.activeElement === win()], [true, true]);
  G.doc.activeElement = G.doc.body; G.sdSync();
  eq('…on nothing of it: left there', G.doc.activeElement === G.doc.body, true);
  G.lists([S1, S2, D4], [], []); G.sdSync();
  G.set({ runs: [S2, D4] }); G.sdSync();
  eq('gone from the store: the window closes', [shown(), G.sd()], [false, null]);
  G.sdSync();
  eq('…and with none open there is nothing to do', G.sd(), null);
  G.set({ runs: RUNS });
  let late;
  G.set({ settings: { [S1.bin_id]: new Promise(r => { late = r; }) } });
  await open('rc', S2.bin_id); G.press(button('rc.sd.prev')); await G.settle();
  eq('an area still being read says so', facts()[1], 'Geometric area: reading…');
  G.press(button('rc.sd.next')); await G.settle(); late({ status: 'run', value: '25' }); await G.settle();
  eq('…and one that comes late isn\'t another sample\'s', facts()[1], 'Geometric area: Not recorded');
  G.sdClose(); G.log(); G.timers();
  G.press(G.doc.querySelectorAll(LISTS.rc)[0]);
  eq('opened: asked for at once', [G.log().map(x => x[1]), G.timers().length], [[S1.bin_id], 0]);
  G.press(button('rc.sd.next')); G.press(button('rc.sd.next'));
  const waits = G.timers();
  eq('gone on: once it has been looked at for a moment', [waits.map(t => t[1]), G.log()], [[250, 250], []]);
  waits.forEach(([fn]) => fn()); await new Promise(r => setImmediate(r));
  eq('…so one gone past isn\'t asked for', G.log().map(x => x[1]), [D4.bin_id]);
  G.set({ defs: {} }); G.press(button('rc.sd.next')); await G.settle();
  eq('with no forms read there is nothing to ask with: it says it couldn\'t be', [facts()[1], G.log()], ['Geometric area: couldn’t be read', []]);
  G.set({ defs: DEFS }); G.sdClose(); G.log();
  const OLD = run('OLD-1', { script: 'A retired script' }), OLDE = run('OLD-2', { script: 'Electrolyzer Retired', Data: E5.Data });
  G.set({ runs: [OLD, OLDE], settings: {} });
  for (const r of [OLD, OLDE]) { G.sdOpen('rc', r.bin_id); await G.settle(); G.sdClose(); }
  eq('last run with a script whose form has no area, or that is gone: read by the first of its kind that has', G.log(), [['settings', OLD.bin_id, 'Fuel Cell Full Analysis'], ['settings', OLDE.bin_id, 'Electrolyzer Pol Curve']]);
  G.set({ runs: RUNS });

  // Escape, a click beside it
  await open('rc', S1.bin_id);
  let stopped = 0;
  const key = k => G.fire('keydown', { key: k, stopPropagation: () => { stopped++; } });
  key('a');
  eq('another key: nothing', [shown(), stopped], [true, 0]);
  G.press(button('rc.rd.new'));
  const menu = G.el('sdNew');
  eq('its menu opens on its first script', [menu.classList.contains('open'), plain(G.doc.activeElement), menu.querySelectorAll('.rd-menu button').map(plain)], [true, 'Fuel Cell Performance Analysisits last', ['Fuel Cell Performance Analysisits last', 'Fuel Cell Durability']]);
  G.sdSync();
  eq('…and stays on it as the run list is read again with nothing changed', plain(G.doc.activeElement), 'Fuel Cell Performance Analysisits last');
  G.log(); menu.querySelectorAll('.rd-menu button').forEach(b => G.press(b));
  eq('…each starting Analysis from this sample', G.log(), [['start', S1.bin_id, 'Fuel Cell Full Analysis'], ['start', S1.bin_id, 'FC Durability']]);
  key('Escape');
  eq('Escape closes the menu first', [shown(), menu.classList.contains('open'), plain(G.doc.activeElement)], [true, false, 'New analysis from this sample']);
  key('Escape');
  eq('…then the window; nothing else hears it', [shown(), stopped], [false, 2]);
  await open('rc', S1.bin_id);
  const veil = G.el('sdVeil'), click = (down, up) => { G.fire('pointerdown', { target: down }); G.fire('click', { target: up }); return shown(); };
  eq('a press begun in it and let go beside it (text selected) leaves it open, as does a click in it', [click(G.el('sdName'), veil), click(win(), win())], [true, true]);
  G.fire('pointerdown', { target: veil }); G.fire('click', { target: veil, detail: 2 });
  eq('…nor does the second click of a double click on Details, which lands beside it', shown(), true);
  eq('a click beside it closes it', click(veil, veil), false);
  eq('…and then nothing listens', click(veil, veil), false);

  // the keyboard on nothing: it was in a help card since gone
  const [heard, capture] = G.doc.heard.keydown, press = (k, target) => heard({ key: k, target, stopPropagation() {} });
  press('Escape', G.doc.body);
  eq('Escape with no window open: nothing', shown(), false);
  await open('rc', S1.bin_id); G.press(button('rc.rd.new'));
  press('Escape', G.el('aList')); press('a', G.doc.body);
  eq('Escape elsewhere, or another key on nothing: not the window\'s', [shown(), G.el('sdNew').classList.contains('open')], [true, true]);
  press('Escape', G.doc.body); const first = [shown(), G.el('sdNew').classList.contains('open')]; press('Escape', G.doc.body);
  eq('Escape on nothing: its menu first, then the window, ahead of what else listens', [first, shown(), capture], [[true, false], false, true]);

  // on a phone, where the page is laid out as wide as Recall's table
  const V = G.win.visualViewport, box = () => ['left', 'top', 'width', 'height'].map(k => G.el('sdVeil').style[k] || '');
  const at = o => { Object.assign(V, o); V.on.scroll(); return box(); };
  await open('rc', S1.bin_id);
  eq('on a screen as wide as the page, scrollbar and all: over the whole of it', box(), ['', '', '', '']);
  eq('…and magnified there too', at({ width: 700, height: 440, scale: 2, offsetLeft: 90 }), ['', '', '', '']);
  G.sdClose(); await open('rc', S1.bin_id);
  eq('…or opened so', box(), ['', '', '', '']);
  G.sdClose(); Object.assign(V, { width: 390, height: 780, scale: 1, offsetLeft: 258, offsetTop: 113 }); G.win.innerWidth = 1328;
  await open('rc', S1.bin_id);
  eq('on a phone: where the screen is', box(), ['258px', '113px', '390px', '780px']);
  eq('…following it', at({ offsetLeft: 300, offsetTop: 200.4 }), ['300px', '200px', '390px', '780px']);
  eq('…but for a pinch, which magnifies it', at({ width: 195, height: 390, scale: 2, offsetLeft: 350 }), ['300px', '200px', '390px', '780px']);
  Object.assign(V, { width: 640, height: 320, scale: 1.22, offsetLeft: 40, offsetTop: 10 }); V.on.resize(); G.win.on.resize();
  eq('…turned, the page magnified by that: where the screen is, as wide', box(), ['40px', '10px', '640px', '320px']);
  Object.assign(V, { width: 195, height: 390, scale: 2, offsetLeft: 350, offsetTop: 200 });
  G.sdClose(); await open('rc', S1.bin_id);
  eq('…opened under a pinch: the size of the screen', box(), ['350px', '200px', '390px', '780px']);
  eq('…zoomed out until the page fits: over the whole of it', at({ width: 1328, height: 2656, scale: 0.29, offsetLeft: 0, offsetTop: 0 }), ['', '', '', '']);
  G.sdClose(); Object.assign(V, { width: 390, height: 780, scale: 1, offsetLeft: 350, offsetTop: 200 }); await open('rc', S1.bin_id);
  G.sdClose(); Object.assign(V, { width: 1425, height: 900, scale: 1, offsetLeft: 0, offsetTop: 0 }); G.win.innerWidth = 1440; V.on.resize(); G.win.on.resize();
  eq('…closed, it follows nothing', box(), ['350px', '200px', '390px', '780px']);
  await open('rc', S1.bin_id);
  eq('…and open again on a wide screen: over the whole of it', box(), ['', '', '', '']);
  G.sdClose();

  // its buttons
  const rowAt = r => G.doc.querySelectorAll('#viewRunsHost tr.run-row').find(x => x.dataset.job === r.bin_id);
  await open('rc', S1.bin_id); G.log(); G.doc.scrolled = [];
  G.press(button('rc.rd.xlsx'));
  eq('Download xlsx: its workbook, the window left open', [G.log(), shown()], [[['xlsx', S1.bin_id]], true]);
  G.press(button('rc.sd.run'));
  eq('Open the run: closed, Recall with its run open, the filters left alone', [shown(), G.log(), G.doc.scrolled, G.doc.activeElement.dataset.k], [false, [['tab', 'view'], ['open', S1.bin_id]], ['at-' + S1.bin_id], S1.bin_id]);
  const detail = new El(G.doc, 'tr', { class: 'detail-row' }), host = G.el('viewRunsHost');
  host.appendChild(detail); host.children.splice(host.children.indexOf(rowAt(S1)) + 1, 0, host.children.pop());
  G.rcShowRun(S1.bin_id);
  eq('…already open: left open', G.log(), [['tab', 'view']]);
  const listed = (until, o) => { G.lists([S2], [], []); G.set(Object.assign({ claim: false, family: '', listed: { until, draw: () => G.lists([S2, S3], [], []) } }, o)); G.rcShowRun(S3.bin_id); return G.log().map(x => x[0]); };
  eq('left out: its own kind of cell shown, then claiming ended, then the filters cleared, no more than it takes', [listed('family fc', { family: 'elx' }), listed('claim', { claim: true }), listed('clear', {}), listed('clear', { claim: true, family: 'fc' }), listed('claim', { claim: true, family: 'elx' })],
     [['tab', 'family fc', 'open'], ['tab', 'claim', 'open'], ['tab', 'clear', 'open'], ['tab', 'claim', 'clear', 'open'], ['tab', 'family fc', 'claim', 'open']]);
  eq('…not there at all: Recall, and nothing opened', listed('never', { family: 'elx' }), ['tab', 'family fc', 'clear', 'family ']);
  G.lists([S1, S2, D4], [], []);
  await open('rc', S1.bin_id); G.log(); G.set({ pane: 2 });
  G.press(button('rc.sd.edit')); await G.settle();
  eq('Edit in Admin: closed, and Admin › Cell build asked for this sample', [shown(), G.log()], [false, [['gate', 8, { key: S1.bin_id, from: 2 }]]]);
  G.adminClose();
  eq('…the code not given: Admin opens next where it was', G.pane(), [2, null]);
  G.set({ code: 'x', samples: [{ key: S1.bin_id }] });
  const foot8 = () => plain(G.el('admFoot')), stale = async (o, meanwhile) => {
    G.set({ samples: [{ key: S1.bin_id }], pane: 2 }); let done; const answer = new Promise((yes, no) => { done = { yes, no }; }); answer.catch(() => {});
    G.admin(Object.assign({ held: null, refresh: answer }, o));
    const opened = G.admBuildOpen(S2.bin_id), said = [G.log().map(x => x[0] === 'pane' ? x : x[0]), foot8()];
    if (meanwhile) meanwhile();
    return { said, end: async (how, got) => { if (done[how]) done[how](got); await opened; return [G.log().filter(x => x[0] !== 'gate').map(x => (x[0] === 'pane' ? x : x[0])), foot8()]; } };
  };
  await G.admBuildOpen(S1.bin_id);
  eq('…unlocked, with the sample in its list: ticked', G.log().map(x => (x[0] === 'pane' ? x : x[0])), ['gate', ['pane', 8, S1.bin_id]]);
  const BOTH = [{ key: S1.bin_id }, { key: S2.bin_id }];
  let st = await stale({});
  eq('…stored since Admin read them: Admin opens at once, and says it is reading them again', st.said, [['gate', ['pane', 8, null], 'refresh'], 'Reading the stored samples again: this one was stored after Admin last read them…']);
  eq('…then with the sample ticked', await st.end('yes', BOTH), [[['pane', 8, S2.bin_id]], 'as it is']);
  st = await stale({});
  eq('…or says it is gone', (await st.end('yes', [{ key: S1.bin_id }]))[1], 'The sample asked for is no longer stored.');
  st = await stale({});
  eq('…or that they couldn\'t be read', await st.end('no', new Error('no answer')), [[], 'The stored samples couldn’t be read again (no answer), so the one asked for isn’t listed. Close Admin and try again.']);
  const left = [() => G.el('admModal').classList.remove('show'), () => { G.set({ pane: 3 }); G.admin({ pane: 3 }); }, () => G.admin({ tick: S1.bin_id }), () => G.admin({ pane: 8 })], went = [];
  for (const meanwhile of left) { st = await stale({}, meanwhile); G.log(); went.push((await st.end('yes', BOTH))[0].map(x => (x === 'list' ? 'list' : x))); G.el('admModal').classList.add('show'); }
  eq('…never from under someone gone on meanwhile: closed, or on another tab, nothing; a sample ticked, or Admin closed and opened again, the list alone, with what it was missing', went, [[], [], ['list'], ['list']]);
  G.log(); st = await stale({}, () => G.admin({ tick: S1.bin_id }));
  eq('…which stays as it is when they couldn\'t be read', (await st.end('no', new Error('x')))[0], []);
  st = await stale({ held: {} });
  eq('…while a change is being written: ticked as the tab is drawn again after it', [st.said[0].includes('refresh'), G.pane()[1].key], [false, S2.bin_id]);
  G.admin({ held: {} }); await G.admBuildOpen(S1.bin_id);
  eq('…one that is listed too', G.pane()[1].key, S1.bin_id);
  G.admin({ held: null });

  // ── Comparisons' name column: as wide as the longest name with its ⓘ, or the longest build (a letter is 10 px, 5 in a build's line) ──
  const colList = (id, rowHtml) => { const d = new El(G.doc, 'div', { id }); d.innerHTML = rowHtml; G.doc.body.appendChild(d); return d; };
  const NAMED = '<div class="cmp-prow"><span class="cmp-pcell"><span class="cmp-pname">a</span><span class="bld-line">b</span></span><i class="pick-grip"></i></div>';
  const cmpL = colList('fitCmp', NAMED), trL = colList('fitTr', '<div class="cmp-prow"><span class="cmp-pname">a</span></div>');
  const fit = (list, runs) => { G.set({ runs }); return G.nameColFit(list); };
  const LONG = run('N'.repeat(30), built({ membrane: 'M' })), WIDE = run('N', built({ membrane: 'M'.repeat(70) }));
  eq('…a name, with its button; Trends\' list, which has neither, as before; a build; and never under its least', [fit(cmpL, [LONG, S2]), fit(trL, [LONG, WIDE]), fit(cmpL, [WIDE, S2]), fit(cmpL, [run('N', built({ membrane: 'M' }))])], [332, 304, 354, 250]);
  const pickL = G.el('cmpPick'); pickL.innerHTML = NAMED; const grip = pickL.querySelector('.pick-grip'); pickL.querySelector('.cmp-pcell').rect = { left: 0, top: 0, width: 300, height: 30 }; pickL.querySelector('.cmp-prow').clientWidth = 1000; G.log();
  G.nameColDrag({ currentTarget: grip, button: 0, preventDefault() {} }); G.drag()[0](-50); G.drag()[1]();
  eq('its grip narrows the cell, name and build together', [pickL.style['--pick-namew'], G.log()], ['250px', [['room', 'cmpPick', 250]]]);
  G.set({ runs: RUNS });

  // nobody signed in
  G = load(page, null);
  G.set({ runs: RUNS }); G.lists([S1], [], []);
  G.sdOpen('rc', S1.bin_id); await G.settle();
  eq('with no sign-in: no Analysed by, as in Recall\'s table', G.doc.querySelectorAll('.sd-facts dt').map(plain), ['Stand', 'Geometric area', 'Run date', 'Last analysis']);

  // ── the page's markup and wiring ──
  const has = t => page.includes(t);
  ok('Recall\'s column: its heading after Stand, a cell in every row, the band over it', has("<th>Stand</th><th>Cell build</th>${owners ?") && has('<td class="bld-cell">${sdCellHtml(r)}</td>') && has('${(VF_CLAIM ? 6 : 5) + (owners ? 1 : 0)}'));
  ok('Comparisons\' list: the ⓘ by each name and the build under it, each row with its key', /<div class="cmp-prow\$\{[^\n]*" data-key="\$\{escapeAttr\(k\)\}">/.test(page) && has("</span>${sdInfoHtml('cmp', r)}</span>\n        ${sdLineHtml(r)}</span>"));
  ok('…the custom plot\'s too', has('<div class="cmp-prow cp-prow" data-key="${escapeAttr(k)}">') && has("</span>${sdInfoHtml('cmp', run)}</span>\n          ${sdLineHtml(run)}"));
  eq('both legends: the ⓘ after the name, the build under it with its unit', [page.split("${sdInfoHtml('leg', run)}").length + page.split("${run ? sdInfoHtml('leg', run) : ''}").length, page.split('${sdLineHtml(run, true)}').length + page.split("${run ? sdLineHtml(run, true) : ''}").length], [4, 4]);
  ok('the run list read again reaches the window, after the lists behind it are drawn', /if \(document\.getElementById\('view-compare'\)\.classList\.contains\('active'\)\) cmpRender\(\);\n    sdSync\(\);/.test(page));
  ok('the window stands outside the page it covers', page.indexOf('id="sdVeil"') > page.lastIndexOf('</script>') && page.indexOf('<div class="shell') < page.indexOf('<script>\n', page.indexOf('<div class="shell')));
  ok('a statistical curve\'s group in the legend has no ⓘ: it isn\'t a sample', /<div class="cmp-grp stat\$\{/.test(page) && !fnSrc(page, 'sdInfoHtml').includes('stat'));
  ok('…and its heading keeps its own layout', has("  .cmp-grp:not(.stat) .nm.cmp-rename-target { flex: 0 1 auto; }"));
  ok('Recall\'s headings: the arrow of the one sorted by beside its name, the unit under both', has('${escapeHtml(label)}<span class="car">${caret(k)}</span>`\n    + (unit ? `<span class="vr-unit">'));
  ok('…with no room of its own: a tight heading would take a line more', has("  .runs-table th .car { display: inline-block; width: 0;"));
  ok('the open run\'s menu is its own', has("rdNewHtml(entry, key, 'rdNew-' + key)"));
  ok('New analysis from this sample closes it', /async function lkStartFrom\(key, script\) \{\n  document\.querySelectorAll\('\.rd-new\.open'\)[^\n]*\n  sdClose\(true\);/.test(page));
  ok('the menu there opens upward, the foot being at the window\'s bottom', has('.sd-foot .rd-menu { top: auto; bottom: calc(100% + 6px);'));
}

const MUTANTS = [
  // the build in brief
  ["a side's layer never shown", "bfValue(entry, sbKey(side, 'type')) || bfValue(entry, sbKey(side, 'layer'))", "bfValue(entry, sbKey(side, 'type'))"],
  ["…or before its type", "bfValue(entry, sbKey(side, 'type')) || bfValue(entry, sbKey(side, 'layer'))", "bfValue(entry, sbKey(side, 'layer')) || bfValue(entry, sbKey(side, 'type'))"],
  ["the sides the wrong way round", "anode: of('anode'), cathode: of('cathode') };", "anode: of('cathode'), cathode: of('anode') };"],
  ["no build stored: taken for one with nothing in it", "  if (!sbStoredOf(entry.sample_name, [entry])) return null;\n  const of", "  const of"],
  ["the cell without its lot", "escapeHtml(b.membrane) + (b.lot ? ' ' + dim(`lot ${b.lot}`) : '')", "escapeHtml(b.membrane)"],
  ["a membrane's name as markup", "b.membrane ? escapeHtml(b.membrane) +", "b.membrane ? b.membrane +"],
  ["a lot with no membrane not said", "dim(b.lot ? `Membrane lot ${b.lot}` : 'Membrane not recorded')", "dim('Membrane not recorded')"],
  ["a side not recorded left blank", "${escapeHtml(b.anode || '—')} <span class=\"bld-bar\">", "${escapeHtml(b.anode)} <span class=\"bld-bar\">"],
  ["…or a line of dashes with neither side", "    + (b.anode || b.cathode ? `<span>", "    + (true ? `<span>"],
  ["Details opening the row it is in", "onclick=\"event.stopPropagation(); sdOpen('rc', this.dataset.k)\">Details", "onclick=\"sdOpen('rc', this.dataset.k)\">Details"],
  ["the unit with no loading before it", "(unit && last && bfValue(entry, sbKey(last, 'loading')) ? ' mg/cm²' : '')", "(unit ? ' mg/cm²' : '')"],
  ["…in the list to add too", "  return `<span class=\"bld-line${sdBrief(entry) ? '' : ' none'}\"", "  return `<span class=\"bld-line${sdBrief(entry) ? '' : ''}\""],
  ["the ⓘ always the list's", "onclick=\"sdOpen('${from}', this.dataset.k)\">${SD_INFO}", "onclick=\"sdOpen('cmp', this.dataset.k)\">${SD_INFO}"],
  // the key values
  ["analyses in the order stored", "[...new Set(data.map(d => String(d.Analysis || '')).filter(Boolean))].sort(byAnaOrder).forEach(a => {\n    const got = sampleMetrics", "[...new Set(data.map(d => String(d.Analysis || '')).filter(Boolean))].forEach(a => {\n    const got = sampleMetrics"],
  ["a test read as steps", "(sdIsTest(a) ? sdTestValues(a, got) : (SD_VALUES[anaOf(a)] || []).map(row))", "((SD_VALUES[anaOf(a)] || []).map(row))"],
  ["an old bucket's values missed", "(SD_VALUES[anaOf(a)] || []).map(row))", "(SD_VALUES[a] || []).map(row))"],
  ["…every value of an analysis with no list", ".sort(byMetricOrder(a)).slice(0, 3);", ".sort(byMetricOrder(a));"],
  ["…in the order stored", ".index !== false).sort(byMetricOrder(a)).slice(0, 3);", ".index !== false).slice(0, 3);"],
  ["…or none, with none of those listed stored", "rows.length ? rows : others().map(row)", "rows.length || SD_VALUES[anaOf(a)] ? rows : others().map(row)"],
  ["…or one Recall leaves out", ".filter(m => (regMetric(a, m) || {}).index !== false)", ""],
  ["a value's tooltip as short as the value", "const full = r.e ? `${fmtNum(r.e.value)}${r.e.unit ? ' ' + r.e.unit : ''}` : '';", "const full = '';"],
  ["…without its unit", "`${fmtNum(r.e.value)}${r.e.unit ? ' ' + r.e.unit : ''}`", "`${fmtNum(r.e.value)}`"],
  ["minutes to a place", "'%': 1, min: 0 };", "'%': 1, min: 1 };"],
  ["why a value is blank not said", "      if (!e) return why && { a, name, e: null, where: why };", "      if (!e) return null;"],
  ["a value's conditions from another step", "const at = read.find(x => (x.d.step || '') === e.step && x.v === e.value);", "const at = read[read.length - 1];"],
  ["over its steps as stored, not as shown", ".map(([, v]) => ({ d, v: shownValue(a, name, v).value })));", ".map(([, v]) => ({ d, v })));"],
  ["over the steps of every analysis", "const read = data.filter(d => d.Analysis === a).flatMap(", "const read = data.flatMap("],
  ["a range of one step", "over: e.count > 1 && !e.total ?", "over: !e.total ?"],
  ["…or of steps added together", "over: e.count > 1 && !e.total ?", "over: e.count > 1 ?"],
  ["steps added together given one step", "where: e.total ? sdTogether(e.total.map(([step]) => step)) : sdWhere(", "where: sdWhere("],
  ["…those with no name passed over", "lkAnd([...named, other && (other === 1 ? 'an unnamed step' : `${other} unnamed steps`)])", "lkAnd(named)"],
  ["…two of them called one", "(other === 1 ? 'an unnamed step' : `${other} unnamed steps`)", "'an unnamed step'"],
  ["a change over cycles given its conditions", "/^ΔV/.test(name) ? 'first to last cycle' : conditionSummary(", "conditionSummary("],
  ["the gas flows with the conditions", "conditionSummary({ T_C, RH_pct, P_value, P_unit })].filter(Boolean).join(' · ');", "conditionSummary(cond || {})].filter(Boolean).join(' · ');"],
  ["alive told as dead", "alive('Hours to death') ? 'still alive when last analysed' :", ""],
  ["RH cycles of a sample still alive read 'of N tested'", "!alive('RH cycles to death') && has('RH cycles tested') ?", "has('RH cycles tested') ?"],
  ["a gain told as a loss", "% ${loss < 0 ? 'gained' : 'lost'} by the end`", "% lost by the end`"],
  ["crossover at the start left out with none at the end", " || row('|j_xover|', 'j_xover initial', 'at the start'),", ","],
  ["an electrolyzer's end voltage without its start", "row('Voltage at the end', 'V_final', has('V_initial') ? `${num('V_initial')} at the start` : '')", "row('Voltage at the end', 'V_final', '')"],
  ["…or none with no end", " || row('Voltage at the start', 'V_initial', ''),", ","],
  ["two places for a voltage", "const SD_PLACES = { V: 3,", "const SD_PLACES = { V: 2,"],
  ["a small value shown as 0.03", "const places = Math.min(6, Math.max(least, v ? 1 - Math.floor(Math.log10(v)) : 0));", "const places = least;"],
  ["crossover always to two places", "(unit === 'mA/cm²' && v >= 10 ? 1 : SD_PLACES[unit])", "SD_PLACES[unit]"],
  ["hours always to one place", "const keep = unit === 'h' ? 0 : least;", "const keep = least;"],
  ["a loss's sign left off", "return (value < 0 ? '−' : signed && value > 0 ? '+' : '') + text;", "return (signed && value > 0 ? '+' : '') + text;"],
  ["a change with no sign", "return (value < 0 ? '−' : signed && value > 0 ? '+' : '') + text;", "return (value < 0 ? '−' : '') + text;"],
  ["a cell called a step", "stepWord(r.a).toLowerCase()))].join(' or ');\n  const narrowed", "'step'))].join(' or ');\n  const narrowed"],
  ["a condition in force in Recall not said", "narrowed ? 'whatever its conditions' : 'as in Recall’s columns'", "'as in Recall’s columns'"],
  ["…asked of a test with no conditions", "const narrowed = steps.some(r => vfCondScope(r.a));", "const narrowed = false;"],
  ["a whole test called its best step", "const note = !steps.length ? 'The whole test' :", "const note ="],
  ["the last column for nothing", "over = rows.some(r => r.over);", "over = true;"],
  ["a letter on every value", "const first = !i || rows[i - 1].a !== r.a,", "const first = true,"],
  ["the same two ends twice", "[...new Set(r.over.map(v => say(r, v)))].join(' – ')", "r.over.map(v => say(r, v)).join(' – ')"],
  ["at least not said", "${r.e.censored ? '≥ ' : ''}${say(r, r.e.value)}", "${say(r, r.e.value)}"],
  ["an electrolyzer's letter untinted", "anaFamily(r.a) === 'elx' ? ' elx' : ''}\" role=\"img\"", "''}\" role=\"img\""],
  // the window
  ["the page behind left in reach", "  document.querySelector('.shell').inert = true;              // the page behind is out of the keyboard's reach too, and\n", ""],
  ["…or never given back", "  document.querySelector('.shell').inert = false;\n  document.body", "  document.body"],
  ["the page behind scrolling under it", "  document.body.style.overflow = 'hidden';                    // stays where it is scrolled\n", ""],
  ["…or never again", "  document.body.style.overflow = '';\n  const row = !away", "  const row = !away"],
  ["the focus left behind it", "  sdDraw();\n  veil.querySelector('.sd-win').focus();\n}", "  sdDraw();\n}"],
  ["a stand for an electrolyzer", "  if (fams.has('fc')) facts.push(['Stand',", "  facts.push(['Stand',"],
  ["an unread date as one", "  if (entry.run_date) facts.push(['Run date', lkDate(entry.run_date)]);", "  facts.push(['Run date', lkDate(entry.run_date)]);"],
  ["people with no sign-in", "  if (LK_ME) facts.push(['Analysed by', escapeHtml(sdWho(entry, LK_ME, _viewPeople)) || none('Not recorded')]);", "  facts.push(['Analysed by', escapeHtml(sdWho(entry, LK_ME, _viewPeople)) || none('Not recorded')]);"],
  ["the first to analyse it first", "const by = lkBy(entry).slice().reverse(), claims", "const by = lkBy(entry).slice(), claims"],
  ["one who analysed and claimed it twice", ".map(c => c.e).filter(e => !by.includes(e));", ".map(c => c.e);"],
  ["You within a sentence", "`; claimed by ${who(claims).replace(/^You\\b/, 'you')}`", "`; claimed by ${who(claims)}`"],
  ["the area of the sample before", "const at = SD && SD.key === key && document.getElementById('sdArea');", "const at = SD && document.getElementById('sdArea');"],
  ["an area that can't be read called not recorded", "} catch (e) { text = null; }\n  const at = SD", "} catch (e) { text = ''; }\n  const at = SD"],
  ["areas that disagree: neither shown", "values = f.status === 'disagree' ? f.values : f.value === undefined ? [] : [f.value];", "values = f.value === undefined ? [] : [f.value];"],
  ["the area read with a script that has none", "const script = has(entry.script) ? entry.script :", "const script = true ? entry.script :"],
  ["an electrolyzer's gases on a fuel cell", "!runFamilies(entry).has('fc') ? 'elx' : 'fc', units", "true ? 'elx' : 'fc', units"],
  ["…or a fuel cell's on an electrolyzer", "const fam = /^PT[LE]$/i.test(layer('anode')) || !runFamilies(entry).has('fc') ? 'elx' : 'fc', units", "const fam = 'fc', units"],
  ["a tape asked of a side with none", "    if (sbBare(layer(side)) && row.startsWith('tape')) return", "    if (false) return"],
  ["a loading with no unit", "row === 'loading' && v && isFinite(v) ? `${v} ${units[side] || 'mg/cm²'}` : v", "v"],
  ["where the build came from left out", "    <div class=\"sd-from\">${escapeHtml(from[0].toUpperCase() + from.slice(1))}</div>`;", "    `;"],
  ["no way to add a build", "None of its runs recorded one.</span>${admin('Add it in Admin')}</div>`;", "None of its runs recorded one.</span></div>`;"],
  ["Open the run, from Comparisons", "sdRun()\">${SD.from === 'rc' ? 'Open the run' : 'Open in Recall'}</button>", "sdRun()\">Open the run</button>"],
  ["…its help card's name", "data-name=\"${SD.from === 'rc' ? 'Open the run' : 'Open in Recall'}\"", "data-name=\"Open the run\""],
  ["‹ and › with nowhere to go", "win.querySelector('.sd-nav').hidden = at < 0 || keys.length < 2;", "win.querySelector('.sd-nav').hidden = false;"],
  ["…shown for a sample no longer listed", "win.querySelector('.sd-nav').hidden = at < 0 || keys.length < 2;", "win.querySelector('.sd-nav').hidden = keys.length < 2;"],
  ["counted from 0", "`${at + 1} of ${keys.length}`", "`${at} of ${keys.length}`"],
  ["‹ from the first to nowhere", "SD.key = keys[(at + by + keys.length) % keys.length];", "SD.key = keys[(at + by) % keys.length];"],
  ["› past the last to nowhere", "SD.key = keys[(at + by + keys.length) % keys.length];", "SD.key = keys[at + by + (at + by < 0 ? keys.length : 0)];"],
  ["the next sample from halfway down", "  win.querySelector('.sd-body').scrollTop = 0;\n", ""],
  ["…never said", "  win.querySelector('.sd-said').textContent = `", "  void `"],
  ["the list of another tab gone through", "cmp: ['#cmpPick .cmp-prow', 'key']", "cmp: ['#cmpCurves .cmp-grp', 'cmpkey']"],
  ["closed: the focus to nowhere", "  if (row) row.querySelector('.sd-open').focus();\n}", "}"],
  ["…back to where it was opened, not to the sample it was on", "  const row = !away && sdRows(from).find(x => sdRowKey(from, x) === key);", "  const row = !away && sdRows(from)[0];"],
  ["drawn again though nothing changed", "  if (sig !== SD.sig) {\n", "  {\n"],
  ["not drawn again when it has", "const sig = JSON.stringify([entry, _viewPeople, REG]);", "const sig = SD.key;"],
  ["…the focus lost with what it was on", "  (again && !again.closest('[hidden]') ? again : win).focus();\n", ""],
  ["…or taken from where it still is", "  if (had === null || (win.contains(now) && !now.closest('[hidden]'))) return;\n", "  if (had === null) return;\n"],
  ["…or from outside the window", "  if (had === null || (win.contains(now)", "  if ((win.contains(now)"],
  ["…on a script of a menu now closed", "had === 'rc.rd.new.script' ? 'rc.rd.new' : had", "had"],
  ["…on ‹ or › with nowhere to go now", "(win.contains(now) && !now.closest('[hidden]'))", "win.contains(now)"],
  ["…or put back on it there", "again && !again.closest('[hidden]') ? again : win", "again || win"],
  ["a sample gone from the store left up", "  if (!entry) { sdClose(); return; }\n  const keys", "  if (!entry) return;\n  const keys"],
  ["Escape closing the window under an open menu", "  if (!menu) { sdClose(); return; }\n  menu.classList", "  sdClose(); if (!menu) return;\n  menu.classList"],
  ["…or leaving the focus in the closed menu", "  menu.classList.remove('open');\n  menu.querySelector('button').focus();\n}\n// With the focus on nothing", "  menu.classList.remove('open');\n}\n// With the focus on nothing"],
  ["…or heard by what is under it", "  if (ev.key !== 'Escape') return;\n  ev.stopPropagation();\n  const menu = document.querySelector('#sdVeil", "  if (ev.key !== 'Escape') return;\n  const menu = document.querySelector('#sdVeil"],
  ["any key closing it", "  if (ev.key !== 'Escape') return;\n  ev.stopPropagation();\n  const menu = document.querySelector('#sdVeil", "  ev.stopPropagation();\n  const menu = document.querySelector('#sdVeil"],
  ["text selected out of the window closing it", "ev.target.id === 'sdVeil' && SD.down === ev.target && !(ev.detail > 1)) sdClose();", "ev.target.id === 'sdVeil' && !(ev.detail > 1)) sdClose();"],
  ["…or a double click on Details", "SD.down === ev.target && !(ev.detail > 1)) sdClose();", "SD.down === ev.target) sdClose();"],
  ["Escape on nothing not heard", "{ if (SD && ev.target === document.body) sdKey(ev); }, true);", "{ if (SD && false) sdKey(ev); }, true);"],
  ["…or heard from anywhere", "{ if (SD && ev.target === document.body) sdKey(ev); }, true);", "{ if (SD) sdKey(ev); }, true);"],
  ["…or with no window open", "{ if (SD && ev.target === document.body) sdKey(ev); }, true);", "{ if (SD || ev.target === document.body) sdKey(ev); }, true);"],
  ["…or after what else listens", "{ if (SD && ev.target === document.body) sdKey(ev); }, true);", "{ if (SD && ev.target === document.body) sdKey(ev); });"],
  ["…where a press begins never kept", " onpointerdown=\"if (SD) SD.down = event.target\" onclick=\"sdBackdrop(event)\"", " onpointerdown=\"\" onclick=\"sdBackdrop(event)\""],
  ["a click in the window closing it", "if (SD && ev.target.id === 'sdVeil' &&", "if (SD &&"],
  // its buttons
  ["Open the run with the window still open", "function sdRun() {\n  const { key } = SD;\n  sdClose(true);\n", "function sdRun() {\n  const { key } = SD;\n"],
  ["…closing a run already open", "  if (!(row.nextElementSibling && row.nextElementSibling.classList.contains('detail-row'))) openRunDetail(key);\n  row.query", "  openRunDetail(key);\n  row.query"],
  ["…the filters cleared though it is listed", "  if (!rowOf()) clearAllFilters();\n  if (!rowOf()) vfSetFamily('');", "  clearAllFilters();\n  if (!rowOf()) vfSetFamily('');"],
  ["…another kind of cell shown left as it is", "  if (!rowOf() && vfFamily() && fams.length && !fams.includes(vfFamily())) vfSetFamily(fams[0]);\n", ""],
  ["…claiming ended first", "  if (!rowOf() && vfFamily() && fams.length && !fams.includes(vfFamily())) vfSetFamily(fams[0]);\n  if (!rowOf() && VF_CLAIM) vfSetClaim(false);\n", "  if (!rowOf() && VF_CLAIM) vfSetClaim(false);\n  if (!rowOf() && vfFamily() && fams.length && !fams.includes(vfFamily())) vfSetFamily(fams[0]);\n"],
  ["…or its own kind chosen when that is shown", "&& fams.length && !fams.includes(vfFamily())) vfSetFamily(fams[0]);", "&& fams.length) vfSetFamily(fams[0]);"],
  ["…one of no kind known left out", "  if (!rowOf()) vfSetFamily('');\n  const row = rowOf();", "  const row = rowOf();"],
  ["…claiming left on", "  if (!rowOf() && VF_CLAIM) vfSetClaim(false);\n", ""],
  ["…a sample not there at all", "  const row = rowOf();\n  if (!row) return;\n  if (!(row.next", "  const row = rowOf();\n  if (!(row.next"],
  ["…out of sight", "  row.querySelector('.sample-cell').scrollIntoView({ block: 'start' });", "  "],
  ["Edit in Admin with the window still open", "function sdEdit() {\n  const { key } = SD;\n  sdClose(true);\n", "function sdEdit() {\n  const { key } = SD;\n"],
  ["…on the tab last shown", "  ADM_CB_WANT = want;\n  ADM_PANE = 8;\n", "  ADM_CB_WANT = want;\n"],
  ["…Admin's list never read again", "  if (!unread) return;\n  const foot", "  return;\n  const foot"],
  ["…or while a change is being written", "  if (ADM_HELD) { ADM_CB_WANT = want; return; }\n", ""],
  ["…or what was asked for let go of then", "  if (ADM_HELD) { ADM_CB_WANT = want; return; }\n", "  if (ADM_HELD) return;\n"],
  ["…or without saying so", "  foot.textContent = 'Reading the stored samples again: this one was stored after Admin last read them…';\n", ""],
  ["…the sample not ticked once it is there", "  if (!failed) { ADM_CB_WANT = want; admPane(8); }\n", "  if (!failed) admPane(8);\n"],
  ["…that they couldn't be read not said", "  try { await adminRefresh(); } catch (e) { failed = e.message || 'no answer'; }\n", "  try { await adminRefresh(); } catch (e) { return; }\n"],
  ["…that it is gone not said", "  if (!ADM_PICKS.admCbList.size) foot.textContent = failed ?", "  if (failed) foot.textContent = failed ?"],
  ["…drawn over Admin closed meanwhile", "  if (ADM_PANE !== 8 || !document.getElementById('admModal').classList.contains('show')) return;\n", "  if (ADM_PANE !== 8) return;\n"],
  ["…over another tab", "  if (ADM_PANE !== 8 || !document.getElementById('admModal').classList.contains('show')) return;\n", "  if (!document.getElementById('admModal').classList.contains('show')) return;\n"],
  ["…over Admin opened again meanwhile", "  if (ADM_STATE.cb !== was || ADM_PICKS.admCbList.size) {", "  if (ADM_PICKS.admCbList.size) {"],
  ["…over a sample ticked meanwhile", "  if (ADM_STATE.cb !== was || ADM_PICKS.admCbList.size) {", "  if (ADM_STATE.cb !== was) {"],
  ["…or their lists left without it", "{ if (!failed) admPickAgain('admCbList', admCbRows()); return; }", "{ return; }"],
  ["…or drawn again for nothing", "{ if (!failed) admPickAgain('admCbList', admCbRows()); return; }", "{ admPickAgain('admCbList', admCbRows()); return; }"],
  ["…or read each time", "unread = ADM_CODE && !ADM_SAMPLES.some(r => r.key === key);", "unread = ADM_CODE;"],
  ["Admin left on the tab asked for, its code never given", "  if (ADM_CB_WANT) { ADM_PANE = ADM_CB_WANT.from; ADM_CB_WANT = null; }\n", ""],
  ["New analysis from it with the window still open", "x.classList.remove('open'));\n  sdClose(true);\n  switchTab('analysis');", "x.classList.remove('open'));\n  switchTab('analysis');"],
  ["…the last script it ran not said", "${s === entry.script ? '<span class=\"rd-last\">its last</span>' : ''}</button>`).join('')}", "</button>`).join('')}"],
  // on a phone
  ["the window over the whole of a page wider than the screen", "  const wide = !!v && window.innerWidth > v.width * by + 40;                 // 40: more than a scrollbar\n", "  const wide = false;\n"],
  ["…or laid out small, zoomed out", "Math.max(1, v.scale)", "v.scale"],
  ["…a scrollbar taken for that", "v.width * by + 40;", "v.width * by;"],
  ["…or a page magnified", "window.innerWidth > v.width * by + 40;", "window.innerWidth > v.width + 40;"],
  ["…shrinking as it is magnified", "  if (wide && !why && by > 1.01) return;\n", ""],
  ["…turned, and left where it was", "  if (wide && !why && by > 1.01) return;\n", "  if (wide && why !== 'open' && v && v.scale > 1.01) return;\n"],
  ["…or wider than the screen then", "const by = v && why !== 'turned' ? Math.max(1, v.scale) : 1; ", "const by = v ? Math.max(1, v.scale) : 1; "],
  ["…a turn not heard", "window.addEventListener('resize', () => { if (SD) sdPlace('turned'); });", "window.addEventListener('resize', () => { if (SD) sdPlace(); });"],
  ["…as small as what is magnified shows", "style.width = px(v && v.width * by); style.height = px(v && v.height * by);", "style.width = px(v && v.width); style.height = px(v && v.height);"],
  ["…not placed as it opens", "  sdPlace('open');\n", ""],
  ["…not following the screen", ".addEventListener(t, () => { if (SD) sdPlace(); }));", ".addEventListener(t, () => {}));"],
  // what goes with opening it, and the area
  ["a filter's list left open behind it", "  document.querySelectorAll('.vf-pop.show').forEach(x => x.classList.remove('show'));\n  document.querySelectorAll('.rd-new.open').forEach(x => x.classList.remove('open'));\n  VF_STEP_POP_FOR", "  document.querySelectorAll('.rd-new.open').forEach(x => x.classList.remove('open'));\n  VF_STEP_POP_FOR"],
  ["…or a menu", "  document.querySelectorAll('.rd-new.open').forEach(x => x.classList.remove('open'));\n  VF_STEP_POP_FOR = null;\n", "  VF_STEP_POP_FOR = null;\n"],
  ["…or a conditions list taken for open", "  document.querySelectorAll('.rd-new.open').forEach(x => x.classList.remove('open'));\n  VF_STEP_POP_FOR = null;\n", "  document.querySelectorAll('.rd-new.open').forEach(x => x.classList.remove('open'));\n"],
  ["an area asked for of each sample gone past", "  SD.wait = 250;\n", ""],
  ["…asked for all the same", "    if (!SD || SD.key !== key) return;\n    if (script) text", "    if (script) text"],
  ["…the first one kept waiting", "sig: '', down: null, wait: 0 };", "sig: '', down: null, wait: 250 };"],
  ["with no forms read, an area called not recorded", "let text = Object.keys(scriptDefs).length ? '' : null; ", "let text = ''; "],
  ["a statistical curve's group gone through as a sample", ".filter(row => row.querySelector('.sd-open')); }", "; }"],
  // what names it, and what is text
  ["not a dialog over the page", " aria-modal=\"true\" aria-labelledby=\"sdName\"", " aria-labelledby=\"sdName\""],
  ["the ⓘ with no name", "class=\"sd-i sd-open\" aria-label=\"${escapeAttr(`Sample details, ${entry.sample_name || ''}`)}\"", "class=\"sd-i sd-open\""],
  ["‹ with no name", " aria-label=\"Previous sample in the list\"", ""],
  ["a sample of both kinds called one", "${['fc', 'elx'].filter(f => fams.has(f))\n    .map(f => `<span class=\"sd-fam", "${['fc', 'elx'].filter(f => fams.has(f)).slice(0, 1)\n    .map(f => `<span class=\"sd-fam"],
  ["…its gases by its kind alone", "const fam = /^PT[LE]$/i.test(layer('anode')) || !runFamilies", "const fam = !runFamilies"],
  ["its menu starting from nothing", "rdNewHtml(entry, SD.key, 'sdNew')", "rdNewHtml(entry, '', 'sdNew')"],
  ["the open run's menu mistaken for its own", "rdNewHtml(entry, key, 'rdNew-' + key)", "rdNewHtml(entry, key, 'sdNew')"],
  ["markup: a name", "<h2 id=\"sdName\">${escapeHtml(entry.sample_name || '—')}</h2>", "<h2 id=\"sdName\">${entry.sample_name || '—'}</h2>"],
  ["…a stand", "entry.stand ? escapeHtml(entry.stand) :", "entry.stand ? entry.stand :"],
  ["…people", "escapeHtml(sdWho(entry, LK_ME, _viewPeople))", "sdWho(entry, LK_ME, _viewPeople)"],
  ["…a script", "escapeHtml([scriptDisplayName(entry.script || ''), lkDate(entry.timestamp)].filter(Boolean).join(', '))", "[scriptDisplayName(entry.script || ''), lkDate(entry.timestamp)].filter(Boolean).join(', ')"],
  ["…an area", "at.innerHTML = text ? escapeHtml(text) :", "at.innerHTML = text ? text :"],
  ["…a side's value", "return td(escapeHtml(row === 'loading' && v && isFinite(v) ? `${v} ${units[side] || 'mg/cm²'}` : v));", "return td(row === 'loading' && v && isFinite(v) ? `${v} ${units[side] || 'mg/cm²'}` : v);"],
  ["…a membrane", "${td(escapeHtml(bfValue(entry, 'membrane')))}", "${td(bfValue(entry, 'membrane'))}"],
  ["…a membrane lot", "${td(escapeHtml(bfValue(entry, 'membrane_lot')))}", "${td(bfValue(entry, 'membrane_lot'))}"],
  ["…where a build came from", "<div class=\"sd-from\">${escapeHtml(from[0].toUpperCase() + from.slice(1))}</div>", "<div class=\"sd-from\">${from[0].toUpperCase() + from.slice(1)}</div>"],
  ["…where a value was measured", "<td class=\"sd-w\">${escapeHtml(r.where)}</td>", "<td class=\"sd-w\">${r.where}</td>"],
  ["…a value's name", "<span>${escapeHtml(r.name)}</span></div></th>", "<span>${r.name}</span></div></th>"],
  ["…a lot in Recall", "dim = text => `<span class=\"bld-lot\">${escapeHtml(text)}</span>`;", "dim = text => `<span class=\"bld-lot\">${text}</span>`;"],
  ["…a side in Recall", " <span class=\"bld-bar\">|</span> ${escapeHtml(b.cathode || '—')}</span>`", " <span class=\"bld-bar\">|</span> ${b.cathode || '—'}</span>`"],
  ["…a build in Comparisons", "title=\"${escapeAttr(text)}\">${escapeHtml(text)}</span>`;\n}\n// The ⓘ", "title=\"${escapeAttr(text)}\">${text}</span>`;\n}\n// The ⓘ"],
  ["a lot cut short in Recall's column told nowhere", "sdLine(entry, true, true)", "sdLine(entry, true)"],
  // the lists behind it
  ["Comparisons' name column too narrow for a name and its ⓘ", "    w += 28;\n", ""],
  ["…or for the build under it", "    for (const r of _viewRuns) w = Math.max(w, ctx.measureText(sdLine(r)).width);\n", ""],
  ["…or as wide as that in the name's size", "    ctx.font = `normal ${ls.fontWeight} ${ls.fontSize} ${ls.fontFamily}`;\n", ""],
  ["…its grip moving the name alone", "row.querySelector('.cmp-pcell, .cmp-pname, .cp-pname');", "row.querySelector('.cmp-pname, .cp-pname');"],
  ["…a statistical curve's heading laid out as a sample's", "  .cmp-grp:not(.stat) .nm.cmp-rename-target { flex: 0 1 auto; }", "  .cmp-grp .nm.cmp-rename-target { flex: 0 1 auto; }"],
  ["Recall's sort arrow taking a line of a tight heading", "  .runs-table th .car { display: inline-block; width: 0;", "  .runs-table th .car { display: inline-block;"],
  ["Recall's sort arrow on a line of its own", "${escapeHtml(label)}<span class=\"car\">${caret(k)}</span>`\n    + (unit ? `<span class=\"vr-unit\">${escapeHtml(unit)}</span>` : '') + '</th>';", "${escapeHtml(label)}`\n    + (unit ? `<span class=\"vr-unit\">${escapeHtml(unit)}</span>` : '') + `<span class=\"car\">${caret(k)}</span></th>`;"],
  ["Recall's table without the column", "      <td class=\"bld-cell\">${sdCellHtml(r)}</td>\n", ""],
  ["…its band one short", "<th colspan=\"${(VF_CLAIM ? 6 : 5) + (owners ? 1 : 0)}\"></th>", "<th colspan=\"${(VF_CLAIM ? 5 : 4) + (owners ? 1 : 0)}\"></th>"],
  ["the list to add with no way to say which sample a row is", "${rowPicked ? ' picked' : ''}\" data-key=\"${escapeAttr(k)}\">", "${rowPicked ? ' picked' : ''}\">"],
  ["…the custom plot's", "<div class=\"cmp-prow cp-prow\" data-key=\"${escapeAttr(k)}\">", "<div class=\"cmp-prow cp-prow\">"],
  ["the run list read again and the window left as it was", "cmpRender();\n    sdSync();\n", "cmpRender();\n"],
];

(async () => {
  await checks(PAGE);
  let caught = 0;
  quiet = true;
  for (const [what, from, to] of MUTANTS) {
    if (PAGE.split(from).length !== 2) { fail++; console.log(`  FAIL break "${what}": its text is on the page ${PAGE.split(from).length - 1} times`); continue; }
    failed = false;
    try { await checks(PAGE.replace(from, () => to)); } catch (e) { failed = true; }
    if (failed) caught++; else { fail++; console.log(`  FAIL break not caught: ${what}`); }
  }
  quiet = false;
  pass += caught;
  console.log(`${pass} passed, ${fail} failed (${caught} of ${MUTANTS.length} breaks caught)`);
  process.exit(fail ? 1 : 0);
})();
