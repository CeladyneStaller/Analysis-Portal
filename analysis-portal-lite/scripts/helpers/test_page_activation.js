/* Offline harness for the Activation chart's page parts (app/templates/index.html; December 17, 2026): the page's own
   functions, taken from its source and run headless. A break-in figure read in hours, its current and voltage paired
   (cmpActHoursPer, cmpActRead); the holds found as runs, a straddled minute none, grouped across the chart within
   10 mV and listed by the time a curve spends in each (cmpActRuns, cmpActHolds, cmpActHoldGroups: the curves on the
   chart, hidden ones too, and the members of its means); a sample's steps joined end to end in step order, a step
   not on the chart after those before it (cmpActOffset); the current density at a Held at voltage only, the voltage
   every point (cmpActLine, cmpActHold, cmpActNote); a mean that waits for a voltage, says why, leaves out a step not
   held at it and says when its members start apart (cmpStatData, cmpActStartsNote); joining keeps typed ranges
   (cmpActJoinView); Recall's cells for A-8 (b): j_max the larger, V @ j_max from its step, Duration the steps' sum
   (sampleMetrics), and Trends' points the same (trRunValues); Trends' minutes and unranked values (trUnitOf,
   UNTINTED_METRICS); the type's entries (CMP_TYPES, its help, its legend values, its mean, cmpAsks, COLUMN_ORDER); a
   point on the lower panel read in volts (chartPointToData); an exported legend note fitted (cmpFitNote). Then small
   breaks of them that these checks must catch. Every name and number is invented.

   Run:  node scripts/helpers/test_page_activation.js */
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
function ok(label, cond) { eq(label, !!cond, true); }
function near(label, got, want, tol) {
  const a = [].concat(got), b = [].concat(want);
  eq(label, a.length === b.length && a.every((x, i) => typeof x === 'number' && Math.abs(x - b[i]) <= tol) ? 'near' : got,
     a.length === b.length && a.every((x, i) => typeof x === 'number' && Math.abs(x - b[i]) <= tol) ? 'near' : want);
}

// A declaration's whole source, from its start to the brace that closes it (a function's body, an object's literal).
function declSrc(page, head) {
  const i = page.indexOf('\n' + head);
  if (i < 0) throw new Error('no ' + head);
  let depth = 0, j = page.indexOf('{', i + head.length - 1);
  for (; j < page.length; j++) {
    if (page[j] === '{') depth++;
    else if (page[j] === '}' && --depth === 0) break;
  }
  const end = page[j + 1] === ';' ? j + 2 : j + 1;
  return page.slice(i + 1, end);
}
const fnSrc = (page, name) => declSrc(page, `function ${name}(`);
// An array declaration's source, from its start to the bracket that closes it.
function arrSrc(page, head) {
  const i = page.indexOf('\n' + head);
  if (i < 0) throw new Error('no ' + head);
  let depth = 0, j = page.indexOf('[', i);
  for (; j < page.length; j++) {
    if (page[j] === '[') depth++;
    else if (page[j] === ']' && --depth === 0) break;
  }
  return page.slice(i + 1, j + 1) + ';';
}
function lineSrc(page, head) {
  const i = page.indexOf('\n' + head);
  if (i < 0) throw new Error('no ' + head);
  return page.slice(i + 1, page.indexOf(';\n', i) + 1);
}
// The activation helpers, as one block: from their heading to the end of cmpSetAHold.
function actBlock(page) {
  const i = page.indexOf('\n// ── activation (December 2026)');
  if (i < 0) throw new Error('no activation block');
  const last = declSrc(page, 'function cmpSetAHold(');
  return page.slice(i + 1, page.indexOf(last) + last.length);
}

function load(page) {
  const src = `
    var _regByName = {}, REG = { analyses: {} }, CMP_TYPE = 'activation';
    var CMP_OPT = { ajoin: true, ahold: '' }, CMP_SEL = new Map(), CMP_SERIES = new Map(), CMP_HIDDEN = new Set();
    var SELECTED = [], RUNS = [], CMP_STATS = [], CMP_VIEW = null, RENDERS = 0, CMP_PICKING = false, CMP_PICKED = new Set();
    var VF_COND = {}, CMP_FAILED = new Map();
    function cmpUnitsFor(run) { return (run.Data || []).map(d => ({ step: d.step })); }
    function escapeHtml(s) { return String(s); }
    function conditionSummary(c) { return c && c.T_C ? c.T_C + ' °C' : ''; }
    function anaOf(a) { return a; }
    function canonMetric(n) { return n; }
    function fmtNum(v) { return String(v); }
    function cmpSelected() { return SELECTED; }
    function cmpRender() { RENDERS++; }
    function cmpNameOf(k, stored) { return stored || k; }
    function cmpMeasure(t, font) { return String(t).length * parseFloat(font) * 0.5; }
    const document = { getElementById: () => null, querySelector: () => SVG };
    var SVG = null;
    ${lineSrc(page, 'const regAnalysis =')}
    ${lineSrc(page, 'const regMetric =')}
    ${lineSrc(page, 'const regReduces =')}
    ${declSrc(page, 'const vfColParts =')}
    ${lineSrc(page, 'const CMP_CLEAN_LINE =')}
    ${lineSrc(page, 'const CMP_IR_PLOT =')}
    ${lineSrc(page, 'const cmpAnalysisOf =')}
    ${lineSrc(page, 'const zip =')}
    ${declSrc(page, 'const FCDUR_LIFETIMES =')}
    ${declSrc(page, 'const CMP_TYPES = {')}
    ${declSrc(page, 'const CMP_TYPE_HELP = {')}
    ${declSrc(page, 'const CMP_METRICS =')}
    ${declSrc(page, 'const CMP_AVG_MODE =')}
    ${declSrc(page, 'const METRIC_DIR =')}
    ${lineSrc(page, 'const UNTINTED_METRICS =')}
    ${lineSrc(page, 'const cmpKey =')}
    ${lineSrc(page, 'const cmpWholeType =')}
    ${lineSrc(page, 'const cmpElxType =')}
    ${lineSrc(page, 'const cmpUnitAna =')}
    ${lineSrc(page, 'const cmpHasView =')}
    ${lineSrc(page, 'const TR_SEP =')}
    ${lineSrc(page, 'const trUnitId =')}
    ${arrSrc(page, 'const COLUMN_ORDER =')}
    const cmpRunFor = k => RUNS.find(r => r.key === k);
    ${actBlock(page)}
    ${lineSrc(page, 'const CMP_ACT_NO_MEAN =')}
    ${['cmpActNote', 'cmpStateOf', 'cmpWaitsFor', 'cmpStatData', 'cmpAverage', 'cmpAverageKV', 'cmpInterp', 'cmpMonotonicOn', 'cmpStoredStep',
       'cmpAsks', 'unitValues', 'shownValue', 'metricDir', 'sampleMetrics', 'chartPointToData', 'cmpFitNote',
       'trRunValues', 'cmpActJoinView', 'cmpActStartsNote', 'trendPoints', 'vfCondScope'].map(n => fnSrc(page, n)).join('\n')}
    ${lineSrc(page, 'const CMP_ACT_NO_HOLD =')}
    ${lineSrc(page, 'const cmpActNoMean =')}
    ${declSrc(page, 'const TR_UNIT =')}
    ${declSrc(page, 'const TR_UNIT_OF =')}
    ${fnSrc(page, 'trUnitOf')}
    ${declSrc(page, 'const TR_QUANTITY =')}
    this.out = { cmpActHoursPer, cmpActRead, cmpActRuns, cmpActRunTimes, cmpActHolds, cmpActHoldGroups, cmpActHoldList,
                 cmpActOffset, cmpActHold, cmpActHoldGroup, cmpActLine, cmpActOpts, cmpActNote, cmpActJoinView, cmpActStartsNote,
                 trendPoints,
                 cmpStatData, cmpAsks, sampleMetrics, chartPointToData, trUnitOf, cmpFitNote, trRunValues,
                 CMP_TYPES, CMP_TYPE_HELP, CMP_METRICS, CMP_AVG_MODE, CMP_ACT_NO_MEAN, CMP_ACT_NO_HOLD, TR_QUANTITY,
                 UNTINTED_METRICS, COLUMN_ORDER, TR_SEP,
                 consts: { near: CMP_ACT_NEAR, flow: CMP_ACT_FLOW, run: CMP_ACT_RUN, held: CMP_ACT_HELD_H } };
    this.set = (k, v) => { eval(k + ' = v'); };
    this.get = (k) => eval(k);
  `;
  const ctx = { console, Map, Set, WeakMap, Math, JSON, Object, Array, String, Number, isFinite };
  vm.runInNewContext(src, ctx);
  return ctx;
}

// An activation figure's series as the store sends it: current density on the first axis, its voltage on the twin,
// against time in `unit` (minutes, hours or seconds).
function fig(unit, xs, js, vs, o = {}) {
  return { plot_type: 'activation', axes: [
    { xlabel: `Time (${unit})`, ylabel: o.ylabel || 'Current density (A/cm²)', is_twin: false,
      lines: [{ label: 'Current density', x: xs, y: js }] },
    { xlabel: '', ylabel: 'Voltage (V)', is_twin: true,
      lines: [{ label: 'Voltage', x: o.vx || xs, y: vs }] }] };
}
const range = (n, f) => Array.from({ length: n }, (_, i) => f(i));
// A b1: 3 minutes at OCV, then 87 at 0.60 V, a point a minute (stored in minutes).
const B1 = () => fig('min', range(90, i => i), range(90, i => i < 3 ? 0.0004 : 0.5 + i * 0.002),
                     range(90, i => i < 3 ? 0.95 : 0.6));
// A b2: 2 minutes at OCV, then 10-minute holds at 0.80 and 0.50 V, each switch a minute that straddles both (their
// mean); 2 h, stored in hours.
function b2v(i) {
  if (i < 2) return 0.95;
  const k = i - 2;
  if (k > 0 && k % 10 === 0) return 0.65;
  return Math.floor(k / 10) % 2 === 0 ? 0.80 : 0.50;
}
const B2 = () => fig('hr', range(120, i => i / 60), range(120, i => b2v(i) === 0.95 ? 0.0004
                       : b2v(i) === 0.80 ? 0.3 : b2v(i) === 0.50 ? 1.2 : 0.75), range(120, i => b2v(i)));

const REGISTRY = {
  activation: {
    j_max: { name: 'j_max', unit: 'A/cm²', better: 1 },
    'V @ j_max': { name: 'V @ j_max', unit: 'V', follows: 'j_max' },
    Duration: { name: 'Duration', unit: 'min', total: true },
  },
  polcurve: { OCV: { name: 'OCV', unit: 'V', better: 1 } },
};

function checks(page) {
  const C = load(page), f = C.out;
  C.set('_regByName', REGISTRY);

  // ── reading a figure ──
  eq('hours per unit of a stored time axis', ['Time (hr)', 'Time (min)', 'Time (s)', 'Time (h)', ' Time (min) ',
     'Time', 'Time (days)', '', null].map(f.cmpActHoursPer), [1, 1 / 60, 1 / 3600, 1, 1 / 60, null, null, null, null]);
  eq('… the unit the label ends with', [f.cmpActHoursPer('Time (min) from the start (h)'), f.cmpActHoursPer('Time (s) elapsed')],
     [1, null]);
  const b1 = B1(), r1 = f.cmpActRead(b1);
  eq('a figure in minutes read in hours, its voltage paired point for point, where it ends',
     [r1.t.length, r1.t[60], r1.j[60], r1.v[60], r1.tv.length, r1.end], [90, 1, 0.5 + 60 * 0.002, 0.6, 90, 89 / 60]);
  ok('… read once', f.cmpActRead(b1) === r1);
  const b2 = B2(), r2 = f.cmpActRead(b2);
  eq('one in hours as hours', [r2.t[60], r2.end], [1, 119 / 60]);
  eq('no current density: unread', f.cmpActRead(fig('min', [0, 1], [1, 1], [0.6, 0.6], { ylabel: 'Power (W)' })), null);
  eq('no unit of time: unread', f.cmpActRead(fig('days', [0, 1], [1, 1], [0.6, 0.6])), null);
  eq('nothing sent: unread', [f.cmpActRead(null), f.cmpActRead({})], [null, null]);
  const apart = f.cmpActRead(fig('min', [0, 1, 2, 3], [1, 1, 1, 1], [0.6, 0.6, 0.6], { vx: [0, 1, 2] }));
  eq('a voltage on other times: drawn on its own, no point paired, none held', [apart.v, apart.at, apart.tv.length],
     [null, null, 3]);

  // ── runs ──
  eq('the hold rule: 10 mV, over 0.01 A/cm², 2 points, 10 minutes', f.consts, { near: 0.01, flow: 0.01, run: 2, held: 1 / 6 });
  const fx = a => a.map(x => (x == null ? '' : x.toFixed(5)));
  eq('b1: OCV none, then its hold at 0.60 V', fx(r1.at).slice(0, 4), ['', '', '', '0.60000']);
  eq('b2: each hold its voltage; a straddled minute (0.65 V, a run of one) none',
     [fx(r2.at).slice(0, 3), fx(r2.at).slice(11, 14), r2.at.some(x => x != null && Math.abs(x - 0.65) < 0.01)],
     [['', '', '0.80000'], ['0.80000', '', '0.50000'], false]);
  const runs = (vs, js) => fx(f.cmpActRuns({ t: vs.map((_, i) => i / 60), j: js || vs.map(() => 1), v: vs }));
  eq('a run of one is none; of two is', runs([0.6, 0.8, 0.6, 0.6]), ['', '', '0.60000', '0.60000']);
  eq('within 10 mV of the run\'s first, each point its run\'s mean', runs([0.601, 0.607, 0.611, 0.596]),
     ['0.60375', '0.60375', '0.60375', '0.60375']);
  eq('past 10 mV of its first, a new run', runs([0.600, 0.606, 0.611, 0.614, 0.616]),
     ['0.60300', '0.60300', '0.61367', '0.61367', '0.61367']);
  eq('no current (OCV, under 0.01 A/cm²) breaks a run and is none', runs([0.6, 0.6, 0.6, 0.6, 0.6], [1, 1, 0.005, 1, 1]),
     ['0.60000', '0.60000', '', '0.60000', '0.60000']);
  eq('… a negative current counts by its size', runs([0.6, 0.6, 0.6], [-1, -1, -1]), ['0.60000', '0.60000', '0.60000']);
  eq('a point with no number breaks a run', runs([0.6, null, 0.6, 0.6, 0.6]), ['', '', '0.60000', '0.60000', '0.60000']);

  // ── groups, the list ──
  const held = (n, v) => ({ t: range(n, i => i / 60), j: range(n, () => 1), v: range(n, () => v), at: range(n, () => v) });
  const two = (n1, v1, n2, v2) => { const a = held(n1, v1), b = held(n2, v2);
    return { t: range(n1 + n2, i => i / 60), j: a.j.concat(b.j), v: a.v.concat(b.v), at: a.at.concat(b.at) }; };
  eq('a curve\'s hours at each run voltage', f.cmpActRunTimes(two(12, 0.6, 6, 0.8)).map(x => [x.v, Math.round(x.h * 60)]),
     [[0.6, 12], [0.8, 6]]);
  const labels = gs => gs.map(g => g.label);
  eq('listed: a group a curve is held in for 10 minutes or more, lowest first',
     labels(f.cmpActHolds([held(10, 0.8), held(11, 0.5), held(9, 0.6)])), ['0.50', '0.80']);
  eq('… by each curve on its own: two of 6 minutes are none', f.cmpActHolds([held(6, 0.7), held(6, 0.7)]), []);
  eq('… a curve with no pairs or too short none', f.cmpActHolds([null, { t: [0], j: [1], v: [0.6], at: [0.6] },
     { t: [0, 1], j: [1, 1], v: null, at: null }]), []);
  eq('runs within 10 mV of the next one group (a hold at 0.605 V read 0.6047 and 0.6052), named by its time-weighted mean',
     f.cmpActHolds([held(12, 0.6047), held(24, 0.6052)]), [{ label: '0.61', lo: 0.6047, hi: 0.6052 }]);
  eq('… however its time splits between curves', labels(f.cmpActHolds([two(12, 0.6047, 24, 0.6052)])), ['0.61']);
  eq('… one past 10 mV of the next its own group', labels(f.cmpActHolds([held(12, 0.600), held(12, 0.6105)])), ['0.60', '0.61']);
  eq('… a group listed by one curve\'s time, named by all its runs', f.cmpActHolds([held(12, 0.600), held(5, 0.604)]),
     [{ label: '0.60', lo: 0.6, hi: 0.604 }]);
  eq('… b1 and b2 together', labels(f.cmpActHolds([r1, r2])), ['0.50', '0.60', '0.80']);

  // ── the chart: the join, Held at ──
  const SR = new Map([['A::activation::b1', B1()], ['A::activation::b2', B2()], ['A::activation::b10', B1()],
                      ['B::activation::b2', B2()]]);
  C.set('CMP_SERIES', SR);
  C.set('CMP_SEL', new Map([['A', new Set(['b10', 'b2', 'b1'])], ['B', new Set(['b2'])]]));
  C.set('SELECTED', [{ key: 'A', step: 'b1' }, { key: 'A', step: 'b2' }, { key: 'A', step: 'b10' }, { key: 'B', step: 'b2' }]);
  eq('joined: each step from where the one before it ended, in step order (b1, b2, b10)',
     ['b1', 'b2', 'b10'].map(s => f.cmpActOffset('A', s)), [0, 89 / 60, 89 / 60 + 119 / 60]);
  eq('… a sample\'s only step at 0', f.cmpActOffset('B', 'b2'), 0);
  C.set('CMP_SEL', new Map([['A', new Set(['b10', 'b2'])], ['B', new Set(['b2'])]]));
  eq('… a step not on the chart (a mean\'s member) after its sample\'s steps on it that come before it',
     ['b1', 'b3', 'b11'].map(s => f.cmpActOffset('A', s)), [0, 119 / 60, 119 / 60 + 89 / 60]);
  C.set('CMP_SEL', new Map([['A', new Set(['b2'])], ['B', new Set(['b2'])]]));
  C.set('CMP_STATS', [{ type: 'activation', ids: ['A::b1', 'B::b2'], visible: true }, { type: 'polcurve', ids: ['B::b1'], visible: true }]);
  C.set('CMP_SERIES', new Map([...SR, ['B::activation::b1', B1()]]));
  eq('… a step in a mean counts as one on the chart (this chart type\'s means only, its own sample\'s)',
     [f.cmpActOffset('A', 'b1'), f.cmpActOffset('A', 'b2'), f.cmpActOffset('B', 'b2')], [0, 89 / 60, 0]);
  C.get('CMP_STATS')[0].visible = false;
  eq('… not a hidden mean\'s', f.cmpActOffset('A', 'b2'), 0);
  C.set('CMP_SERIES', SR);
  C.set('CMP_STATS', []);
  C.set('CMP_SEL', new Map([['A', new Set(['b10', 'b2', 'b1'])], ['B', new Set(['b2'])]]));
  C.set('CMP_SERIES', new Map([...SR].filter(([k]) => k !== 'A::activation::b1')));
  eq('… a step not read yet adds nothing', f.cmpActOffset('A', 'b2'), 0);
  C.set('CMP_SERIES', SR);
  C.get('CMP_OPT').ajoin = false;
  eq('unjoined: every step at 0', ['b1', 'b2', 'b10'].map(s => f.cmpActOffset('A', s)), [0, 0, 0]);
  C.get('CMP_OPT').ajoin = true;
  eq('Held at lists what the curves on the chart hold', f.cmpActHoldList(), ['0.50', '0.60', '0.80']);
  C.set('CMP_HIDDEN', new Set(['A::b1', 'A::b10']));
  C.set('CMP_ACT_LIST', null);
  eq('… a hidden one\'s too (a mean of it may need it)', f.cmpActHoldList(), ['0.50', '0.60', '0.80']);
  C.set('CMP_HIDDEN', new Set());
  C.set('SELECTED', []);
  C.set('CMP_STATS', [{ type: 'activation', ids: ['B::b2'], visible: true }, { type: 'polcurve', ids: ['A::b1'], visible: true }]);
  C.set('CMP_ACT_LIST', null);
  eq('… with no curve on the chart, a mean\'s members\' (this chart type\'s means only)', f.cmpActHoldList(), ['0.50', '0.80']);
  C.get('CMP_STATS')[0].visible = false;
  C.set('CMP_ACT_LIST', null);
  eq('… not a hidden mean\'s', f.cmpActHoldList(), []);
  // A curve picked for a mean from off the chart, its holds 1.2 mV off the chart's: read with them while picking.
  const OFF = fig('hr', range(120, i => i / 60), range(120, i => b2v(i) === 0.95 ? 0.0004 : b2v(i) === 0.80 ? 0.3 : 1.2),
                  range(120, i => (b2v(i) === 0.50 ? 0.5012 : b2v(i))));
  C.set('CMP_SERIES', new Map([...SR, ['P::activation::b2', OFF]]));
  C.set('CMP_STATS', []);
  C.set('SELECTED', [{ key: 'A', step: 'b2' }]);
  C.set('CMP_PICKING', true);
  C.set('CMP_PICKED', new Set(['A::b2', 'P::b2']));
  C.set('CMP_ACT_LIST', null);
  C.get('CMP_OPT').ahold = '0.50';
  eq('picking: a curve from off the chart read with the chart\'s holds, every held minute of it',
     [f.cmpActHoldGroups().map(g => [g.label, +g.hi.toFixed(6)]), f.cmpActLine('P', 'b2', OFF, 'j').pts.length],
     [[['0.50', 0.5012], ['0.80', 0.8]], f.cmpActRead(OFF).at.filter(x => x != null && Math.abs(x - 0.5012) < 1e-9).length]);
  C.set('CMP_TYPE', 'polcurve');
  C.set('CMP_ACT_LIST', null);
  eq('… not while picking another chart\'s curves', f.cmpActHoldGroups().map(g => [g.label, +g.hi.toFixed(6)]), [['0.50', 0.5], ['0.80', 0.8]]);
  C.set('CMP_TYPE', 'activation');
  C.set('CMP_PICKING', false);
  C.set('CMP_ACT_LIST', null);
  eq('… nor once picking is over', f.cmpActHoldGroups().map(g => [g.label, +g.hi.toFixed(6)]), [['0.50', 0.5], ['0.80', 0.8]]);
  C.get('CMP_OPT').ahold = '';
  C.set('CMP_SERIES', SR);
  C.set('CMP_STATS', []);
  C.set('SELECTED', [{ key: 'A', step: 'b1' }, { key: 'A', step: 'b2' }, { key: 'A', step: 'b10' }, { key: 'B', step: 'b2' }]);
  C.set('CMP_ACT_LIST', null);
  const lj = f.cmpActLine('A', 'b2', SR.get('A::activation::b2'), 'j'), lv = f.cmpActLine('A', 'b2', SR.get('A::activation::b2'), 'v');
  eq('nothing chosen: every point, labelled in hours and its quantity',
     [f.cmpActHold(), lj.pts.length, lj.xlabel, lj.ylabel, lv.xlabel, lv.ylabel],
     ['', 120, 'Time (h)', 'Current density (A/cm²)', 'Time (h)', 'Cell voltage (V)']);
  near('… from where the sample\'s b1 ended', lj.pts[0][0], 89 / 60, 1e-12);
  C.get('CMP_OPT').ahold = '0.50';
  const at = f.cmpActLine('A', 'b2', SR.get('A::activation::b2'), 'j');
  eq('at 0.50 V: the current density only at its minutes held there', [at.pts.length, [...new Set(at.pts.map(p => p[1]))]],
     [r2.at.filter(x => x === 0.5).length, [1.2]]);
  eq('… the voltage every point', f.cmpActLine('A', 'b2', SR.get('A::activation::b2'), 'v').pts.length, 120);
  near('… joined as the current is', f.cmpActLine('A', 'b2', SR.get('A::activation::b2'), 'v').pts[0][0], 89 / 60, 1e-12);
  eq('… a step held elsewhere: no current drawn, and its legend says so',
     [f.cmpActLine('A', 'b1', SR.get('A::activation::b1'), 'j').pts.length, f.cmpActNote('A', 'b1', SR.get('A::activation::b1')),
      f.cmpActNote('A', 'b2', SR.get('A::activation::b2'))], [0, 'not held at 0.50 V', '']);
  eq('… an unread figure no line', f.cmpActLine('A', 'b1', null, 'j'), null);
  C.set('CMP_TYPE', 'polcurve');
  eq('… no note on another chart', f.cmpActNote('A', 'b1', SR.get('A::activation::b1')), '');
  C.set('CMP_TYPE', 'activation');
  // A hold read 0.6047 V for 12 minutes, OCV for one, then 0.6052 V for 24: one group, every held minute drawn.
  const SPLIT = fig('min', range(37, i => i), range(37, i => (i === 12 ? 0.0004 : 1)), range(37, i => (i < 12 ? 0.6047 : i === 12 ? 0.95 : 0.6052)));
  C.set('CMP_SERIES', new Map([...SR, ['C::activation::b1', SPLIT]]));
  C.set('CMP_SEL', new Map([['A', new Set(['b10', 'b2', 'b1'])], ['B', new Set(['b2'])], ['C', new Set(['b1'])]]));
  C.set('SELECTED', [{ key: 'A', step: 'b2' }, { key: 'B', step: 'b2' }, { key: 'C', step: 'b1' }]);
  C.set('CMP_ACT_LIST', null);
  C.get('CMP_OPT').ahold = '0.61';
  eq('a hold split across 0.605 V: one voltage listed, and every minute of it drawn',
     [f.cmpActHoldList(), f.cmpActLine('C', 'b1', SPLIT, 'j').pts.length], [['0.50', '0.61', '0.80'], 36]);
  C.set('SELECTED', [{ key: 'A', step: 'b1' }, { key: 'A', step: 'b2' }, { key: 'B', step: 'b2' }, { key: 'C', step: 'b1' }]);
  C.set('CMP_ACT_LIST', null);
  C.get('CMP_OPT').ahold = '0.60';
  eq('… beside another sample\'s hold at 0.600 V, one voltage for both (named by their time), each drawn whole',
     [f.cmpActHoldList(), f.cmpActLine('C', 'b1', SPLIT, 'j').pts.length, f.cmpActLine('A', 'b1', SR.get('A::activation::b1'), 'j').pts.length],
     [['0.50', '0.60', '0.80'], 36, 87]);
  C.set('CMP_SERIES', SR);
  C.set('CMP_SEL', new Map([['A', new Set(['b10', 'b2', 'b1'])], ['B', new Set(['b2'])]]));
  C.set('SELECTED', [{ key: 'A', step: 'b1' }, { key: 'A', step: 'b2' }, { key: 'A', step: 'b10' }, { key: 'B', step: 'b2' }]);
  C.set('CMP_ACT_LIST', null);
  const LOW = fig('min', range(20, i => i), range(20, () => 1), range(20, () => 0.6047));
  const HIGH = fig('min', range(40, i => i), range(40, () => 1), range(40, () => 0.6058));
  C.set('CMP_SERIES', new Map([['D::activation::b1', LOW], ['E::activation::b1', HIGH]]));
  C.set('SELECTED', [{ key: 'D', step: 'b1' }]);
  C.set('CMP_ACT_LIST', null);
  C.get('CMP_OPT').ahold = '0.60';
  const was = [f.cmpActHoldList(), f.cmpActHold()];
  C.set('SELECTED', [{ key: 'D', step: 'b1' }, { key: 'E', step: 'b1' }]);
  C.set('CMP_ACT_LIST', null);
  eq('the voltage chosen follows its group when a curve added renames it',
     [was, f.cmpActHoldList(), f.cmpActHold(), f.cmpActLine('D', 'b1', LOW, 'j').pts.length], [[['0.60'], '0.60'], ['0.61'], '0.61', 20]);
  C.get('CMP_OPT').ahold = '0.615';
  eq('… a voltage within 10 mV of a group\'s nearest run is that group', f.cmpActHold(), '0.61');
  C.get('CMP_OPT').ahold = '0.6159';
  eq('… one further is none', f.cmpActHold(), '');
  C.set('CMP_SERIES', SR);
  C.set('SELECTED', [{ key: 'A', step: 'b1' }, { key: 'A', step: 'b2' }, { key: 'A', step: 'b10' }, { key: 'B', step: 'b2' }]);
  C.set('CMP_ACT_LIST', null);
  C.get('CMP_OPT').ahold = '0.70';
  eq('a voltage no curve on the chart holds: every point', [f.cmpActHold(), f.cmpActNote('A', 'b1', SR.get('A::activation::b1'))],
     ['', '']);
  ok('… the list says All points', /value="" selected>All points/.test(f.cmpActOpts()));
  C.get('CMP_OPT').ahold = '0.80';
  ok('the list: All points, then each voltage, the one chosen selected',
     /<option value="" >All points<\/option><option value="0.50" >0.50 V<\/option><option value="0.60" >0.60 V<\/option><option value="0.80" selected>0.80 V<\/option>/
       .test(f.cmpActOpts().replace(/\s+/g, ' ').replace(/> </g, '><')));
  C.set('SELECTED', []);
  C.set('CMP_ACT_LIST', null);
  eq('… no list when nothing is held', f.cmpActOpts(), '');

  // ── joining keeps typed ranges ──
  C.set('CMP_VIEW', { x0: 1, x1: 3, y0: 0.5, y1: 1.2, v0: 0.4, v1: 0.9 });
  f.cmpActJoinView();
  eq('joining or parting: the time window goes, the typed current and voltage ranges stay', C.get('CMP_VIEW'),
     { x0: null, x1: null, y0: 0.5, y1: 1.2, v0: 0.4, v1: 0.9 });
  C.set('CMP_VIEW', { x0: 1, x1: 3, y0: null, y1: null });
  f.cmpActJoinView();
  eq('… a window of time alone goes whole, and the chart is drawn again', [C.get('CMP_VIEW'), C.get('RENDERS') >= 2], [null, true]);

  // ── the mean ──
  C.set('SELECTED', [{ key: 'A', step: 'b1' }, { key: 'A', step: 'b2' }, { key: 'B', step: 'b2' }]);
  C.set('CMP_ACT_LIST', null);
  C.set('RUNS', [{ key: 'A', sample_name: '261216_Synth-A', Data: [
                   { Analysis: 'activation', step: 'b1', key_values: { j_max: 0.67, 'V @ j_max': 0.6, Duration: 89 } },
                   { Analysis: 'activation', step: 'b2', key_values: { j_max: 1.2, 'V @ j_max': 0.5, Duration: 119 } }] },
                 { key: 'B', sample_name: '261216_Synth-B', Data: [
                   { Analysis: 'activation', step: 'b2', key_values: { j_max: 1.3, 'V @ j_max': 0.5, Duration: 119 } }] }]);
  C.get('CMP_OPT').ahold = '';
  const st = { ids: ['A::b1', 'A::b2', 'B::b2'], axis: 'y', spread: 'sd' };
  eq('a mean at All points: none, and why', (f.cmpStatData(st) || {}).error, f.CMP_ACT_NO_MEAN);
  C.get('CMP_OPT').ahold = '0.50';
  const m = f.cmpStatData(st);
  eq('at 0.50 V: the b2s\' current density averaged at each hour; b1, not held there, left out and named',
     m && [m.rows.map(r => r.id), m.left.map(r => [r.id, r.why]), m.avg.n, m.avg.pts.length, Object.keys(m.kv),
           m.kv.j_max.n, m.xlabel, m.ylabel],
     [['A::b2', 'B::b2'], [['A::b1', 'not held at 0.50 V']], 2, 61, ['j_max', 'V @ j_max', 'Duration'], 2,
      'Time (h)', 'Current density (A/cm²)']);
  near('… over the hours both cover (A\'s b2 joined after its b1, B\'s from 0)', m && [m.avg.lo, m.avg.hi],
       [89 / 60 + 13 / 60, 119 / 60], 1e-9);
  ok('… and the modal says B\'s b2 starts apart from A\'s',
     m && /^<div class="cmp-box amber">Joined end to end, 261216_Synth-B · b2 starts at 0 h, with no earlier step of its sample on the chart/
       .test(f.cmpActStartsNote(m.rows)));
  C.set('CMP_SEL', new Map([['A', new Set(['b2'])], ['B', new Set(['b2'])]]));
  eq('… nothing to say when they start alike', m && f.cmpActStartsNote(m.rows), '');
  C.set('CMP_SEL', new Map([['A', new Set(['b10', 'b2', 'b1'])], ['B', new Set(['b2'])]]));
  eq('a mean of one step left: none, and why',
     (f.cmpStatData({ ids: ['A::b1', 'A::b2'], axis: 'y', spread: 'sd' }) || {}).error || 'a mean',
     'Fewer than two of these curves are drawn with the chart\'s options, and a mean needs two. Not drawn: '
     + '261216_Synth-A · b1 — not held at 0.50 V.');
  C.set('CMP_SERIES', new Map([['A::activation::b1', fig('min', [0, 1, 2], [0.0004, 0.0004, 0.0004], [0.95, 0.95, 0.95])],
                               ['B::activation::b1', fig('min', [0, 1, 2], [0.0004, 0.0004, 0.0004], [0.95, 0.95, 0.95])]]));
  C.set('SELECTED', [{ key: 'A', step: 'b1' }, { key: 'B', step: 'b1' }]);
  C.set('CMP_ACT_LIST', null);
  eq('no curve held anywhere: the mean says so, not to choose a voltage',
     (f.cmpStatData({ ids: ['A::b1', 'B::b1'], axis: 'y', spread: 'sd' }) || {}).error, f.CMP_ACT_NO_HOLD);
  C.set('CMP_SERIES', SR);
  C.set('CMP_ACT_LIST', null);
  eq('the mean averages along time', [f.CMP_AVG_MODE.activation], ['along']);

  // ── Recall: A-8 (b) ──
  const run = { Data: [
    { Analysis: 'activation', step: 'b1', key_values: { j_max: 0.7463, 'V @ j_max': 0.6, Duration: 89 } },
    { Analysis: 'activation', step: 'b2', key_values: { j_max: 1.306, 'V @ j_max': 0.5, Duration: 359 } },
    { Analysis: 'polcurve', step: 'b4', key_values: { OCV: 0.97 } }] };
  const pick = (o, ks) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, Object.fromEntries(ks.filter(x => x in v)
    .map(x => [x, v[x] instanceof Set ? [...v[x]] : v[x]]))]));
  const KS = ['value', 'step', 'count', 'follows', 'total'];
  eq('j_max the larger, V @ j_max from its step, Duration the steps\' total',
     pick(f.sampleMetrics(run, 'activation'), KS),
     { j_max: { value: 1.306, step: 'b2', count: 2 }, 'V @ j_max': { value: 0.5, step: 'b2', count: 2, follows: 'j_max' },
       Duration: { value: 448, step: 'b2', count: 2, total: [['b1', 89], ['b2', 359]] } });
  const r3 = JSON.parse(JSON.stringify(run));
  r3.Data[0].key_values.j_max = 1.4;
  r3.Data[1].key_values['V @ j_max'] = 0.7;
  eq('… the voltage of the j_max shown, not the larger voltage', pick(f.sampleMetrics(r3, 'activation'), ['value', 'step'])['V @ j_max'],
     { value: 0.6, step: 'b1' });
  const r4 = JSON.parse(JSON.stringify(run));
  delete r4.Data[1].key_values['V @ j_max'];
  eq('… its step without one: blank, not another step\'s', 'V @ j_max' in f.sampleMetrics(r4, 'activation'), false);
  const r5 = JSON.parse(JSON.stringify(run));
  delete r5.Data[1].key_values.Duration;
  eq('… a total of the steps that have one; one alone is its own',
     pick(f.sampleMetrics(r5, 'activation'), ['value', 'step', 'total']).Duration, { value: 89, step: 'b1' });
  eq('one step: its own three', pick(f.sampleMetrics({ Data: [run.Data[0]] }, 'activation'), ['value', 'step', 'count', 'total', 'follows']),
     { j_max: { value: 0.7463, step: 'b1', count: 1 }, 'V @ j_max': { value: 0.6, step: 'b1', count: 1, follows: 'j_max' },
       Duration: { value: 89, step: 'b1', count: 1 } });
  eq('a scope narrows what is summed and read', pick(f.sampleMetrics(run, 'activation', d => d.step === 'b1'), ['value']),
     { j_max: { value: 0.7463 }, 'V @ j_max': { value: 0.6 }, Duration: { value: 89 } });
  eq('across every analysis (no heading): the same, another analysis\'s untouched',
     pick(f.sampleMetrics(run), ['value', 'step']),
     { j_max: { value: 1.306, step: 'b2' }, 'V @ j_max': { value: 0.5, step: 'b2' }, Duration: { value: 448, step: 'b2' },
       OCV: { value: 0.97, step: 'b4' } });
  const tie = { Data: [{ Analysis: 'activation', step: 'b1', key_values: { j_max: 1.0, 'V @ j_max': 0.6 } },
                       { Analysis: 'activation', step: 'b2', key_values: { j_max: 1.0, 'V @ j_max': 0.5 } }] };
  eq('… a tie: the first step\'s, and its voltage', pick(f.sampleMetrics(tie, 'activation'), ['step'])['V @ j_max'], { step: 'b1' });

  // ── Trends, the type's entries ──
  eq('Trends: Duration in minutes under Activation, as stored elsewhere; j_max, V @ j_max in theirs',
     [f.trUnitOf('Duration', 'activation'), f.trUnitOf('Duration', 'durability'), f.trUnitOf('Duration'),
      f.trUnitOf('j_max', 'activation'), f.trUnitOf('V @ j_max', 'activation'), f.trUnitOf('OCV', 'polcurve'),
      f.TR_QUANTITY.min], ['min', '', '', 'A/cm²', 'V', 'V', 'Duration']);
  eq('Trends: V @ j_max and Duration neither better high nor low; j_max ranked',
     [f.UNTINTED_METRICS.has('V @ j_max'), f.UNTINTED_METRICS.has('Duration'), f.UNTINTED_METRICS.has('j_max')], [true, true, false]);
  eq('Recall\'s preferred order: j_max, V @ j_max; Duration after them, unlisted (the electrolyzer durability\'s order kept)',
     [f.COLUMN_ORDER.slice(-2), f.COLUMN_ORDER.includes('Duration')], [['j_max', 'V @ j_max'], false]);
  const TS = f.TR_SEP;
  const ACT = { Data: [
    { Analysis: 'activation', step: 'b1', Conditions: { T_C: 80 }, key_values: { j_max: 0.7463, 'V @ j_max': 0.6, Duration: 89 } },
    { Analysis: 'activation', step: 'b2', Conditions: { T_C: 80 }, key_values: { j_max: 1.306, 'V @ j_max': 0.5, Duration: 359 } },
    { Analysis: 'activation', step: 'b3', Conditions: { T_C: 60 }, key_values: { j_max: 0.9, 'V @ j_max': 0.55, Duration: 30 } },
    { Analysis: 'polcurve', step: 'b4', Conditions: { T_C: 80 }, key_values: { OCV: 0.97 } },
    { Analysis: 'polcurve', step: 'b6', Conditions: { T_C: 80 }, key_values: { OCV: 0.95 } }] };
  const rv = (a, ids) => f.trRunValues(ACT, a, new Set(ids)).map(x => [x.cond, x.m, x.v, x.step]);
  eq('Trends, A-8 (b): a sample\'s break-in steps at one condition one point a value, as in Recall',
     rv('activation', ['b1' + TS + '80 °C', 'b2' + TS + '80 °C']),
     [['80 °C', 'j_max', 1.306, 'b2'], ['80 °C', 'V @ j_max', 0.5, 'b2'], ['80 °C', 'Duration', 448, 'b1 + b2']]);
  eq('… one step picked: its own', rv('activation', ['b1' + TS + '80 °C']),
     [['80 °C', 'j_max', 0.7463, 'b1'], ['80 °C', 'V @ j_max', 0.6, 'b1'], ['80 °C', 'Duration', 89, 'b1']]);
  eq('… a step at another condition its own point', rv('activation', ['b2' + TS + '80 °C', 'b3' + TS + '60 °C'])
     .filter(x => x[1] === 'Duration'), [['80 °C', 'Duration', 359, 'b2'], ['60 °C', 'Duration', 30, 'b3']]);
  eq('… another analysis each step its own, as before', rv('polcurve', ['b4' + TS + '80 °C', 'b6' + TS + '80 °C']),
     [['80 °C', 'OCV', 0.97, 'b4'], ['80 °C', 'OCV', 0.95, 'b6']]);
  eq('… nothing picked, nothing', rv('activation', []), []);
  const ROWS = [{ sample_name: 'S-1', run_date: '2026-12-10', Data: ACT.Data }];
  const tp = id => f.trendPoints(ROWS, id).map(x => [x.v, x.step]);
  eq('Recall\'s own trend chart, A-8 (b): a sample one point, as its cell', [tp('activation\u241fDuration'), tp('activation\u241fV @ j_max')],
     [[[478, 'b1 + b2 + b3']], [[0.5, 'b2']]]);
  C.set('VF_COND', { activation: { T_C: new Set(['80']) } });
  eq('… narrowed as its column is', tp('activation\u241fDuration'), [[448, 'b1 + b2']]);
  C.set('VF_COND', {});
  eq('… another analysis each step, as before', tp('polcurve\u241fOCV'), [[0.97, 'b4'], [0.95, 'b6']]);
  const T = f.CMP_TYPES.activation;
  eq('the chart type: its analysis and plot, whole, two panels, the join its option',
     [T.label, T.analysis, T.plotType, T.full, T.x, T.y, T.y2, T.opts, T.whole, T.stats],
     ['Activation', 'activation', 'activation', true, 'Time from the file’s start (h)', 'Current density (A/cm²)',
      'Cell voltage (V)', [['ajoin', 'Join each sample’s steps end to end']], undefined, undefined]);
  eq('… after Electrode cleaning', Object.keys(f.CMP_TYPES).slice(Object.keys(f.CMP_TYPES).indexOf('cleaning'),
     Object.keys(f.CMP_TYPES).indexOf('cleaning') + 2), ['cleaning', 'activation']);
  eq('… its help, its legend values', [f.CMP_TYPE_HELP.activation, f.CMP_METRICS.activation],
     ['cmp.type.act', ['j_max', 'V @ j_max', 'Duration']]);
  eq('… a step\'s figure asked for whole', f.cmpAsks('activation', 'K', 'b2'),
     [{ key: 'K', analysis: 'activation', step: 'b2', plot_type: 'activation', full: true }]);
  eq('… not another type\'s', f.cmpAsks('cleaning', 'K', 'a2'),
     [{ key: 'K', analysis: 'cleaning', step: 'a2', plot_type: 'cleaning_diagnostics' }]);

  // ── a point on the lower panel ──
  C.set('SVG', { getBoundingClientRect: () => ({ left: 0, top: 0, width: 800, height: 500 }) });
  const scale = { W: 800, H: 500, L: 60, T: 20, iw: 700, ih: 250, x0: 0, x1: 10, y0: 0, y1: 1.5,
                  lower: { T: 300, ih: 150, y0: 0.4, y1: 1.0 } };
  const up = f.chartPointToData({ clientX: 410, clientY: 145 }, scale, '#c');
  const lo = f.chartPointToData({ clientX: 410, clientY: 375 }, scale, '#c');
  near('a point on the upper panel in hours and A/cm²', [up.x, up.y], [5, 0.75], 1e-9);
  near('… on the lower in hours and volts', [lo.x, lo.y], [5, 0.7], 1e-9);
  eq('… which panel each is on', [up.panel || 'y', lo.panel, up.inside, lo.inside], ['y', 'v', true, true]);
  // ── an exported image's legend note ──
  const NOTE = 'b1 · 80 °C · 100 % RH · H₂ 1.5 · Air 2 · not held at 0.50 V';
  const room = t => 5.5 + 4.75 * ('   ' + t).length;     // the stub's widths: 11 px name 'S', 9.5 px note
  eq('a note that fits is as it is', f.cmpFitNote('S', NOTE, room(NOTE)), NOTE);
  eq('too long: the parts before its last give way, nearest the last first; its step and flag stay',
     [f.cmpFitNote('S', NOTE, room('b1 · 80 °C · 100 % RH · … · not held at 0.50 V')),
      f.cmpFitNote('S', NOTE, room('b1 · 80 °C · 100 % RH · … · not held at 0.50 V') - 0.1)],
     ['b1 · 80 °C · 100 % RH · … · not held at 0.50 V', 'b1 · 80 °C · … · not held at 0.50 V']);
  eq('… still too long: cut short', [f.cmpFitNote('S', NOTE, room('b1 ·…')), f.cmpFitNote('S', 'no parts at all here', room('no p…'))],
     ['b1 ·…', 'no p…']);
  eq('… no note, none', [f.cmpFitNote('S', '', 10), f.cmpFitNote('S', null, 10)], ['', '']);
  eq('… the name\'s width counted', f.cmpFitNote('SS', NOTE, room(NOTE)), 'b1 · 80 °C · 100 % RH · H₂ 1.5 · … · not held at 0.50 V');
  eq('… the gap between them belongs to the nearer', [f.chartPointToData({ clientX: 410, clientY: 280 }, scale, '#c').panel || 'y',
     f.chartPointToData({ clientX: 410, clientY: 290 }, scale, '#c').panel], ['y', 'v']);
}

checks(PAGE);

// ── Breaks these checks must catch ──
const PAGE_MUTANTS = [
  ['minutes read as hours', "const CMP_ACT_HOURS = { hr: 1, h: 1, min: 1 / 60, s: 1 / 3600 };", "const CMP_ACT_HOURS = { hr: 1, h: 1, min: 1, s: 1 / 3600 };"],
  ['the unit read anywhere in the label', "  const m = /\\((hr|h|min|s)\\)$/.exec(String(xlabel || '').trim());", "  const m = /\\((hr|h|min|s)\\)/.exec(String(xlabel || ''));"],
  ['the current density from any first axis', "  const main = sr.axes.find(a => !a.is_twin && /^current density/i.test(a.ylabel || ''));",
   "  const main = sr.axes.find(a => !a.is_twin);"],
  ['the voltage paired whatever its times', "    const paired = !!vl && vl.x.length === jl.x.length && vl.x.every((x, i) => x === jl.x[i]);",
   "    const paired = !!vl;"],
  ['the end the first time', "            end: t.length ? t[t.length - 1] : 0 };", "            end: t.length ? t[0] : 0 };"],
  ['a run of one a hold', 'CMP_ACT_RUN = 2,', 'CMP_ACT_RUN = 1,'],
  ['a run of two no hold', 'CMP_ACT_RUN = 2,', 'CMP_ACT_RUN = 3,'],
  ['OCV a hold', "    && Math.abs(r.j[i]) > CMP_ACT_FLOW;", "    && true;"],
  ['20 mV a hold', 'const CMP_ACT_NEAR = 0.010,', 'const CMP_ACT_NEAR = 0.020,'],
  ['a run drifts on point to point', "    while (k < n && flows(k) && Math.abs(r.v[k] - r.v[i]) <= CMP_ACT_NEAR + 1e-9) k++;",
   "    while (k < n && flows(k) && Math.abs(r.v[k] - r.v[k - 1]) <= CMP_ACT_NEAR + 1e-9) k++;"],
  ['a run\'s first point for its voltage', "      for (let m = i; m < k; m++) at[m] = s / (k - i);", "      for (let m = i; m < k; m++) at[m] = r.v[i];"],
  ['a point\'s time not the curve\'s step', "  r.at.forEach(v => { if (v != null) time.set(v, (time.get(v) || 0) + dt); });",
   "  r.at.forEach(v => { if (v != null) time.set(v, (time.get(v) || 0) + 1 / 60 / 2); });"],
  ['any time in a group listed', "    return [...per.values()].some(h => h >= CMP_ACT_HELD_H - 1e-9);", "    return true;"],
  ['runs grouped as met', "  runs.sort((a, b) => a.v - b.v);\n", ''],
  ['the time a group takes added across curves', "    g.runs.forEach(x => per.set(x.c, (per.get(x.c) || 0) + x.h));", "    g.runs.forEach(x => per.set(0, (per.get(0) || 0) + x.h));"],
  ['runs within 10 mV not grouped', "    if (g && x.v - g.hi <= CMP_ACT_NEAR + 1e-9) { g.runs.push(x); g.hi = x.v; }", "    if (false) { g.runs.push(x); g.hi = x.v; }"],
  ['a group within 10 mV of its first only', "    if (g && x.v - g.hi <= CMP_ACT_NEAR + 1e-9) { g.runs.push(x); g.hi = x.v; }",
   "    if (g && x.v - g.lo <= CMP_ACT_NEAR + 1e-9 - 0.005) { g.runs.push(x); g.hi = x.v; }"],
  ['a group named by its runs\' plain mean', "    return { label: (Math.round(g.runs.reduce((s, x) => s + x.v * x.h, 0) / h * 100) / 100).toFixed(2),",
   "    return { label: (Math.round(g.runs.reduce((s, x) => s + x.v, 0) / g.runs.length * 100) / 100).toFixed(2),"],
  ['a group named by its lowest', "    return { label: (Math.round(g.runs.reduce((s, x) => s + x.v * x.h, 0) / h * 100) / 100).toFixed(2),",
   "    return { label: (Math.round(g.lo * 100) / 100).toFixed(2),"],
  ['steps joined in text order', "  .filter(s => s.localeCompare(step, undefined, { numeric: true }) < 0);", "  .filter(s => s.localeCompare(step) < 0);"],
  ['a step not on the chart after them all', "  .filter(s => s.localeCompare(step, undefined, { numeric: true }) < 0);", "  .filter(s => s !== step);"],
  ['a step after itself', "  .filter(s => s.localeCompare(step, undefined, { numeric: true }) < 0);",
   "  .filter(s => s.localeCompare(step, undefined, { numeric: true }) <= 0);"],
  ['the join box ignored', "  if (!CMP_OPT.ajoin) return 0;\n", ''],
  ['a mean\'s steps not joined', "  CMP_STATS.forEach(st => {\n    if (st.type === 'activation' && st.visible) (st.ids", "  [].forEach(st => {\n    if (st.type === 'activation' && st.visible) (st.ids"],
  ['another chart\'s means\' steps joined', "    if (st.type === 'activation' && st.visible) (st.ids || []).forEach(id => { const [k, s] = id.split('::'); if (k === key) out.add(s); });",
   "    if (st.visible) (st.ids || []).forEach(id => { const [k, s] = id.split('::'); if (k === key) out.add(s); });"],
  ['a hidden mean\'s steps joined', "    if (st.type === 'activation' && st.visible) (st.ids || []).forEach(id => { const [k, s] = id.split('::'); if (k === key) out.add(s); });",
   "    if (st.type === 'activation') (st.ids || []).forEach(id => { const [k, s] = id.split('::'); if (k === key) out.add(s); });"],
  ['another sample\'s steps in a mean joined', "const [k, s] = id.split('::'); if (k === key) out.add(s); });", "const [k, s] = id.split('::'); out.add(s); });"],
  ['a hidden curve\'s holds left out', "    cmpSelected().forEach(u => srs.add(", "    cmpSelected().filter(u => !CMP_HIDDEN.has(cmpKey(u.key, u.step))).forEach(u => srs.add("],
  ['a mean\'s members\' holds left out', "    CMP_STATS.filter(st => st.type === 'activation' && st.visible).forEach(st => (st.ids || []).forEach(add));", ""],
  ['another chart\'s means\' members counted', "    CMP_STATS.filter(st => st.type === 'activation' && st.visible).forEach(", "    CMP_STATS.filter(st => st.visible).forEach("],
  ['a hidden mean\'s holds listed', "    CMP_STATS.filter(st => st.type === 'activation' && st.visible).forEach(", "    CMP_STATS.filter(st => st.type === 'activation').forEach("],
  ['picked curves not read', "    if (CMP_PICKING && CMP_TYPE === 'activation') CMP_PICKED.forEach(add);\n", ''],
  ['another chart\'s picks read', "    if (CMP_PICKING && CMP_TYPE === 'activation') CMP_PICKED.forEach(add);", "    if (CMP_PICKING) CMP_PICKED.forEach(add);"],
  ['picks read after picking', "    if (CMP_PICKING && CMP_TYPE === 'activation') CMP_PICKED.forEach(add);", "    if (CMP_TYPE === 'activation') CMP_PICKED.forEach(add);"],
  ['the choice lost when its group is renamed', "  if (named || !isFinite(v)) return named || null;", "  return named || null;"],
  ['any group near or far the choice', "    .filter(x => x.d <= CMP_ACT_NEAR + 1e-9).sort((a, b) => a.d - b.d);", "    .sort((a, b) => a.d - b.d);"],
  ['a voltage no curve holds kept', "const cmpActHold = () => { const g = cmpActHoldGroup(); return g ? g.label : ''; };",
   "const cmpActHold = () => CMP_OPT.ahold || '';"],
  ['the voltage filtered too', "    return { pts: r.tv.map((x, i) => [x + off, r.vv[i]]).filter(p => typeof p[1] === 'number'),",
   "    return { pts: r.tv.map((x, i) => [x + off, r.vv[i]]).filter((p, i) => typeof p[1] === 'number' && (!CMP_OPT.ahold || r.at[i] === +CMP_OPT.ahold)),"],
  ['the voltage not joined', "    return { pts: r.tv.map((x, i) => [x + off, r.vv[i]])", "    return { pts: r.tv.map((x, i) => [x, r.vv[i]])"],
  ['the current not joined', "  return { pts: r.t.map((x, i) => [x + off, r.j[i]])", "  return { pts: r.t.map((x, i) => [x, r.j[i]])"],
  ['every point at a Held at voltage', "  const keep = g ? (r.at ? i => r.at[i] != null && r.at[i] >= g.lo - 1e-9 && r.at[i] <= g.hi + 1e-9 : () => false)\n    : () => true;",
   "  const keep = () => true;"],
  ['a group\'s label voltage alone drawn', "r.at[i] >= g.lo - 1e-9 && r.at[i] <= g.hi + 1e-9", "Math.abs(r.at[i] - +g.label) < 1e-9"],
  ['the current density unlabelled', "           xlabel: 'Time (h)', ylabel: t.y };", "           };"],
  ['the voltage labelled as current', "             xlabel: 'Time (h)', ylabel: t.y2 };", "             xlabel: 'Time (h)', ylabel: t.y };"],
  ['no note for a step not held', "  return l && !l.pts.length ? `not held at ${cmpActHold()} V` : '';", "  return '';"],
  ['a mean at All points', "  if (CMP_TYPE === 'activation' && !cmpActHold()) {\n    return { rows, error: cmpActNoMean() };\n  }\n", ''],
  ['no hold: the mean says to choose one all the same', "const cmpActNoMean = () => (cmpActHoldList().length ? CMP_ACT_NO_MEAN : CMP_ACT_NO_HOLD);",
   "const cmpActNoMean = () => CMP_ACT_NO_MEAN;"],
  ['joining drops the typed ranges', "  if (CMP_VIEW) CMP_VIEW = { ...CMP_VIEW, x0: null, x1: null };", "  CMP_VIEW = null;"],
  ['joining keeps the time window', "  if (CMP_VIEW) CMP_VIEW = { ...CMP_VIEW, x0: null, x1: null };", "  if (CMP_VIEW) CMP_VIEW = { ...CMP_VIEW };"],
  ['joining not drawn again', "  if (!cmpHasView()) CMP_VIEW = null;\n  cmpRender();\n}", "  if (!cmpHasView()) CMP_VIEW = null;\n}"],
  ['every member said to start apart', "  by.forEach(xs => { if (xs.some(([, o]) => o > 0)) xs.forEach(([r, o]) => { if (!(o > 0)) alone.push(r); }); });",
   "  by.forEach(xs => xs.forEach(([r]) => alone.push(r)));"],
  ['no member said to start apart', "  if (!alone.length) return '';\n  const one", "  if (true) return '';\n  const one"],
  ['Trends each step its own point', "  if (regReduces(a)) {", "  if (false) {"],
  ['no analysis reduces', "const regReduces = a => Object.values(_regByName[anaOf(a)] || {}).some(e => e && (e.follows || e.total));",
   "const regReduces = a => false;"],
  ['Recall\'s trend each step its own point', "    if (regReduces(analysis)) {", "    if (false) {"],
  ['Recall\'s trend not narrowed as its column', "      const e = sampleMetrics(r, analysis, vfCondScope(analysis))[metric];", "      const e = sampleMetrics(r, analysis)[metric];"],
  ['Trends\' total said to be one step\'s', "                 step: e.total ? e.total.map(([s]) => s).join(' + ') : e.step })));", "                 step: e.step })));"],
  ['Trends\' steps reduced across conditions', "    units.forEach(u => { if (!by.has(u.cond)) by.set(u.cond, []); by.get(u.cond).push(u.d); });",
   "    units.forEach(u => { if (!by.has('')) by.set('', []); by.get('').push(u.d); });"],
  ['Trends counts what is not picked', "    .filter(u => picked.has(trUnitId(u.d.step, u.cond)));", ";"],
  ['V @ j_max and Duration ranked in Trends', "'DL reduction', 'V @ j_max', 'Duration']);", "'DL reduction']);"],
  ['Duration listed for Recall\'s order', "                      'j_max', 'V @ j_max'];", "                      'j_max', 'V @ j_max', 'Duration'];"],
  ['a step not held in the mean', "\n               : CMP_TYPE === 'activation' ? { why: cmpActNote(key, step, sr) } : {}) };", " : {}) };"],
  ['the mean of the figure, not the curve drawn', "      : CMP_TYPE === 'activation' ? cmpActLine(key, step, sr, 'j') : cmpPickLine(sr);", "      : cmpPickLine(sr);"],
  ['the mean at each x as the axis says', "eis: 'param', ecsa: 'branch', activation: 'along',", "eis: 'param', ecsa: 'branch',"],
  ['V @ j_max the larger voltage', "    if (e.follows && out[e.follows]) {", "    if (false) {"],
  ['V @ j_max from the first unit', "      const u = have.find(x => x.step === lead.step && x.vals[e.follows] === lead.value);", "      const u = have[0];"],
  ['V @ j_max another step\'s where its own has none', "      else delete out[name];\n", ''],
  ['Duration the largest', "    } else if (e.total && have.length > 1) {", "    } else if (false) {"],
  ['the total not said', ", total: have.map(u => [u.step, u.vals[name]]) });", " });"],
  ['Duration in hours in Trends', "const TR_UNIT_OF = { 'activation\\u241fDuration': 'min' };", "const TR_UNIT_OF = {};"],
  ['j_max with no unit in Trends', "  'j_max': 'A/cm²',\n", ''],
  ['a figure asked for thinned', "                          ...(t.full ? { full: true } : {}) }];", " }];"],
  ['no help for the type', "cleaning: 'cmp.type.clean', activation: 'cmp.type.act'", "cleaning: 'cmp.type.clean'"],
  ['no values in the legend', "  activation: ['j_max', 'V @ j_max', 'Duration'],\n", ''],
  ['the lower panel read in the upper\'s y', "  if (lo && vy > (T + ih + lo.T) / 2) {", "  if (false) {"],
  ['a long note left to run under the values', "  if (!s || fits(s)) return s;", "  return s;"],
  ['a note\'s end given way first', "    const t = parts.slice(0, parts.length - 1 - drop).concat('…', parts.slice(-1)).join(' · ');",
   "    const t = parts.slice(0, parts.length - drop).concat('…').join(' · ');"],
  ['a note cut short at once', "  for (let drop = 1; drop <= parts.length - 2; drop++) {", "  for (let drop = 1; drop <= 0; drop++) {"],
  ['the name\'s width not counted', "  const fits = t => nameW + at('   ' + t, 9.5) <= room;", "  const fits = t => at('   ' + t, 9.5) <= room;"],
];
// The time a hold takes, kept across curves by the mutant above.
quiet = true;
for (const [lbl, a, b] of PAGE_MUTANTS) {
  const n = PAGE.split(a).length - 1;
  if (n !== 1) { quiet = false; eq('page mutant anchor found once: ' + lbl, n, 1); quiet = true; continue; }
  failed = false;
  const src = PAGE.replace(a, () => b).replace('\nconst CMP_ACT_NEAR', '\nvar CMP_ACT_T = new Map();\nconst CMP_ACT_NEAR');
  try { checks(src); } catch (e) { failed = true; }   // a mutant that throws is caught too
  quiet = false;
  eq('page mutant caught: ' + lbl, failed, true);
  quiet = true;
}
quiet = false;
console.log(`${pass} passed, ${fail} failed`);
if (fail) process.exitCode = 1;
