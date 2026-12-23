/* Offline harness for the grouped legend of Comparisons (app/templates/index.html; December 2026): what a chart type can be
   grouped by, what a curve has for each field and how it reads, the groups' order, their colours with Colour by group on and
   off, on the dark surface and the light one, the headings with their folding, hiding, removing, renaming and dragging, what
   pointing at one lights, what a saved view keeps, and what an export carries: the image's rows and what the server is told.
   On the chart types with steps, on whole tests, on electrolyzer cells and on the custom plot.
     The page's own script runs whole on its own markup, on a small fake page (page_dom.js), its samples set as the run list
   would be and its curves as the server would answer; nothing of it is a stand-in but the browser. Then small breaks of the
   page that these checks must catch. Every name and number is invented.

   Run:  node scripts/helpers/test_page_grouping.js */
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { El } = require('./page_dom.js');

El.prototype.getContext = () => ({ measureText: t => ({ width: 6 * String(t).length }) });      // a canvas, for a text's width
const PAGE = fs.readFileSync(path.join(__dirname, '..', '..', 'app', 'templates', 'index.html'), 'utf8');

let pass = 0, fail = 0, breaking = false;
function eq(label, got, want) {
  const g = JSON.stringify(got), w = JSON.stringify(want);
  if (g === w) { pass++; return; }
  if (breaking) throw new Error(label);                               // a break caught: no need of the rest
  fail++; console.log('  FAIL ' + label + '\n       got:  ' + g + '\n       want: ' + w);
}

// ── invented samples, as the run list has them ──
const ALEX = 'z.kim@example.com', DANA = 'dana.ortiz@example.com', PARK = 'j.park@example.com';
const PEOPLE = { [ALEX]: 'Alex Kim', [DANA]: 'Dana Ortiz', [PARK]: 'J. Park' };
const A1 = { anode_layer: 'GDL', anode_type: 'GDL-C230', anode_lot: 'GL-12', anode_tape: 'CT-03', anode_tape_lot: 'CTL-07', anode_loading: 0.1 };
const A2 = { anode_layer: 'GDL', anode_type: 'GDL-H14', anode_lot: 'GL-9', anode_loading: 0.05 };
const C1 = { cathode_layer: 'GDE', cathode_type: 'GDE-P40', cathode_lot: 'GE-03', loading: 0.4 };
const C2 = { cathode_layer: 'GDL', cathode_type: 'GDL-C230', cathode_lot: 'GL-11', cathode_tape: 'CT-41', cathode_tape_lot: 'CTL-02', loading: 0.25 };
const WET = { T_C: 80, RH_pct: 100 }, DRY = { T_C: 80, RH_pct: 50 };
const unit = (Analysis, step, Conditions, key_values) => ({ Analysis, step, Conditions, key_values: key_values || { OCV: 0.94, 'V @ 1 A/cm²': 0.65 } });
const run = (name, stand, date, values, more) => Object.assign({ bin_id: 'K-' + name, sample_name: name, timestamp: date + 'T10:00:00Z', run_date: date, stand,
  script: 'Fuel Cell Full Analysis', by: [ALEX], Data: [unit('polcurve', 'b5', WET), unit('polcurve', 'c5', DRY), unit('eis', 'b5', WET, { HFR: 0.05 })] },
  values ? { build: { at: '2026-12-18T10:00:00Z', script: 'FC Durability', values } } : {}, more || {});
const S = {
  a: run('S1-A', 'FCTS 2', '2026-12-18', { membrane: 'BM-15R', membrane_lot: 'ML-2', ...A1, ...C1 }),
  b: run('S1-B', 'FCTS 10', '2026-12-15', { membrane: 'BM-15R', membrane_lot: 'ML-10', ...A1, ...C2 }, { by: [ALEX, DANA] }),
  c: run('S1-C', ' FCTS 2 ', '2026-11-12', { membrane: 'BM-12', ...A2, ...C1, loading: 0.449 }, { by: [], claims: [{ e: PARK, at: '2026-12-01' }] }),
  d: run('S1-D', '', '', null, { by: [], Data: [unit('polcurve', 'b5', WET), unit('polcurve', 'c5', { T_C: 80, RH_pct: 55 }), unit('polcurve', 'b10', WET)] }),
};
delete S.d.run_date;
const FC = [S.a, S.b, S.c, S.d];
const HOSTILE = run('H"1\'<b>', 'FCTS 2 & <i>"co"</i>', '2026-12-01', { membrane: 'constructor' });
const TEST = (name, stand, k) => run(name, stand, '2026-12-0' + k, { membrane: 'BM-' + k }, { script: 'FC Durability', Data: [{ Analysis: 'fc_durability', step: '', Conditions: {}, key_values: { 'Hours to death': 70 + k, 'Hours tested': 80 } }] });
const T1 = TEST('T-1', 'FCTS 1', 1), T2 = TEST('T-2', 'FCTS 2', 2), T3 = TEST('T-3', 'FCTS 1', 3);
const CELL = (name, P, cells) => run(name, '', '2026-12-10', { membrane: 'BM-50E' }, { script: 'Electrolyzer Pol Curve',
  Data: cells.map(c => unit('elx_polcurve', c, { T_C: 80, P_value: P, P_unit: 'barg' }, { 'V @ 1 A/cm²': 1.7 })) });
const E1 = CELL('E-1', 30, ['a1', 'b1']), E2 = CELL('E-2', 3, ['a1', '']);
const MANY = Array.from({ length: 10 }, (_, i) => run('M' + String(i).padStart(2, '0'), i < 9 ? 'FCTS 1' : 'FCTS 2', '2026-12-01', null, { Data: [unit('polcurve', 'b5', WET)] }));

// ── the page ──
let SOURCE = [null, null, null];
function load(page, opts) {
  const o = opts || {};
  if (SOURCE[0] !== page) {
    const body = page.slice(page.indexOf('<body'), page.indexOf('</body>'));
    SOURCE = [page, body.replace(/<script[\s\S]*?<\/script>/g, '').replace(/<!--[\s\S]*?-->/g, '').replace(/^<body[^>]*>/, ''),
              [...page.matchAll(/<script(?![^>]*\bsrc=)([^>]*)>([\s\S]*?)<\/script>/g)].filter(m => !/json/.test(m[1])).map(m => new vm.Script(m[2]))];
  }
  const doc = { activeElement: null, scrolled: [], on: {} };
  doc.root = new El(doc, 'html'); doc.documentElement = doc.root; doc.body = new El(doc, 'body'); doc.head = new El(doc, 'head'); doc.root.appendChild(doc.body);
  doc.body.innerHTML = SOURCE[1].replace('data-who-email="', `data-who-email="${o.me || ''}`);
  Object.assign(doc, { createElement: t => new El(doc, t), createElementNS: (n, t) => new El(doc, t), getElementById: id => doc.root.querySelector('#' + id),
    querySelector: s => doc.root.querySelector(s), querySelectorAll: s => doc.root.querySelectorAll(s), removeEventListener() {},
    addEventListener: (t, f) => { (doc.on[t] = doc.on[t] || []).push(f); }, fire: (t, target) => (doc.on[t] || []).forEach(f => f({ type: t, target, preventDefault() {} })) });
  const kept = Object.assign({}, o.store), media = { matches: false, on: [], addEventListener(t, f) { this.on.push(f); } }, idle = class { observe() {} disconnect() {} };
  const win = { addEventListener() {}, removeEventListener() {}, innerWidth: 1440, innerHeight: 900, scrollX: 0, scrollY: 0, matchMedia: () => media, location: { hash: '', search: '', href: 'http://portal/' }, document: doc };
  const ctx = { document: doc, window: win, console, location: win.location, navigator: { userAgent: '' }, Intl, URL, URLSearchParams, AbortController, performance: { now: () => 0 },
    localStorage: { getItem: k => (k in kept ? kept[k] : null), setItem: (k, v) => { kept[k] = String(v); }, removeItem: k => { delete kept[k]; } },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} }, fetch: () => new Promise(() => {}), setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {}, requestAnimationFrame: () => 0,
    getComputedStyle: () => ({ getPropertyValue: k => (k === '--surface' ? (o.light ? '#ffffff' : '#12171e') : '') }), ResizeObserver: idle, MutationObserver: idle, IntersectionObserver: idle,
    Blob: class {}, FormData: class {}, alert: m => { ctx.said = m; }, confirm: () => true, prompt: () => ctx.answer };
  vm.createContext(ctx);
  SOURCE[2].forEach(s => s.runInContext(ctx));
  const run_ = code => vm.runInContext(code, ctx);
  ctx.XMLSerializer = class { serializeToString(e) { ctx.image = e; return ''; } };
  const G = { doc, kept, ctx, media, run: run_, el: id => doc.getElementById(id), all: s => doc.root.querySelectorAll(s) };
  if (o.me) run_(`LK_ME = { email: '${o.me}', name: 'Alex Kim' }`);
  ctx.PEOPLE_ = PEOPLE; run_('_viewPeople = PEOPLE_; _viewLoaded = true');
  // the samples stored, and a chart type with these on it, [[sample, its steps]], their curves read
  G.put = (runs, type, on) => {
    ctx.runs_ = runs; ctx.on_ = on || runs.map(r => [r, null]); ctx.type_ = type || 'polcurve';
    run_(`_viewRuns = runs_; _viewFams = new Set(['fc', 'elx']); _vfBothFamilies = true; VF_FAMILY = ''; CMP_TYPE = type_; CMP_SEL = new Map(); CMP_HIDDEN = new Set(); CMP_STATS = [];
      on_.forEach(([r, steps]) => CMP_SEL.set(runKey(r), new Set(steps || cmpUnitsFor(r, type_).map(u => u.step))));
      runs_.forEach(r => cmpUnitsFor(r, type_).forEach(u => CMP_SERIES.set(cmpKey(runKey(r), type_ + '::' + u.step), series_(r, type_, u.step))));
      cmpRender();`);
  };
  // a curve as the server answers it
  ctx.series_ = (r, type, step) => {
    const line = (label, d) => ({ label, x: [0, 1, 2], y: [0.9 + d, 0.7 + d, 0.6 + d] }), k = String(r.sample_name).length / 100;
    const axes = type === 'fcdur_hfr' ? [{ title: '', xlabel: 'Hold time (h)', ylabel: 'HFR (mΩ·cm²)', lines: [line('95% RH', k)] }] : type === 'polcurve' ? [{ title: '', xlabel: 'j (A/cm²)', ylabel: 'V', lines: [line('measured', k)] }, { title: 'Power density', xlabel: 'j (A/cm²)', ylabel: 'Power density (mW/cm²)', lines: [line('measured', k)] }]
      : type === 'fcdur_ocv' ? [{ title: '', xlabel: 'Hold time (h)', ylabel: 'Hold OCV (V)', lines: [line('95% RH', k), line('30% RH', k + 0.1), line('bin low', k), line('bin high', k)] }]
      : type === 'activation' ? [{ title: '', xlabel: 'Time (hr)', ylabel: 'Current density (A/cm²)', lines: [line('j', k)] }, { title: '', is_twin: true, xlabel: '', ylabel: 'Voltage (V)', lines: [line('v', k)] }]
      : type === 'elx_pc' ? [{ title: '', xlabel: 'x', ylabel: 'y', lines: [line('Cycle 1', k), line('Cycle 2', k)] }] : [{ title: '', xlabel: 'x', ylabel: 'y', lines: [line('measured', k)] }];
    return { key: r.bin_id, plot: type + '_' + step, plot_type: { elx_pc: 'elx_polcurve' }[type] || type, step, sample_name: r.sample_name, axes };
  };
  return G;
}

// ── what the page shows ──
// An element's words, with a space between its parts.
const plain = el => {
  const own = el._runs.map(r => r[1]).join('') === el._text ? el._runs : [[0, el._text]], n = el.children.length;
  const at = i => own.filter(r => (i < n ? r[0] === i : r[0] >= n)).map(r => r[1]).join('');
  return [...el.children.map((c, i) => at(i) + ' ' + plain(c)), at(n)].join(' ').replace(/\s+/g, ' ').trim();
};
const tick = () => new Promise(done => setImmediate(done));
const colour = el => (/background:\s*([^;]+)/.exec(el.getAttribute('style') || '') || [])[1];
// The legend: each heading as it reads, then under it its samples' names (or, by step, its rows'): [[heading, [names]]].
const legend = G => G.all('#cmpCurves .cmp-group').map(g => [plain(g.querySelector('.cmp-gh')), g.querySelectorAll('.cmp-grp .cmp-rename-target').concat(g.querySelectorAll('.cmp-gcurves .cmp-rename-target')).map(plain)]);
const heads = G => legend(G).map(([h]) => h);
// Its colours: the squares before each heading's name, and before each of its samples'.
const squares = G => G.all('#cmpCurves .cmp-group').map(g => [g.querySelectorAll('.cmp-gh .cmp-sw').map(colour), g.querySelectorAll('.cmp-grp .cmp-sw').map(colour)]);
// The chart's lines: [the curve, its colour, its dash], by what each says it is.
const lines = G => G.all('#cmpChart .ln').map(l => [l.getAttribute('data-c'), l.getAttribute('stroke'), l.getAttribute('stroke-dasharray') || '']);
const rowsDrawn = G => G.all('#cmpCurves .cmp-strow line').map(l => [l.getAttribute('stroke'), l.getAttribute('stroke-dasharray') || '']);
const by = (G, field) => G.run(`grpSetBy('${field}')`);
const head = (G, i) => G.all('#cmpCurves .cmp-gh')[i];
const press = (G, el) => { G.ctx.at_ = el; G.ctx.event = { preventDefault() {}, stopPropagation() {} }; return G.run(`(function () { ${el.getAttribute('onclick')} }).call(at_)`); };
const options = G => G.el('cmpGroupBy').children.map(c => c.tagName === 'OPTGROUP' ? [c.getAttribute('label'), c.children.map(plain)] : plain(c));
const DARK = ['#47b5ff', '#f87171', '#4ade80', '#fbbf24', '#c084fc', '#a3e635', '#22d3ee', '#fb923c'];

async function checks(page) {
  let G = load(page, { me: ALEX });

  // ── what it can be grouped by ──
  G.put(FC);
  const SIDE = s => ['layer', 'type', 'lot', 'tape', 'tape lot', 'loading'].map(r => `${s} ${r}`);
  const count = (names, n) => names.map((x, i) => `${x} (${n[i]})`);
  eq('the fields, by section, each with how many groups it makes of the curves', options(G), ['None', ['Sample', ['Test stand (3)', 'Analysed by (4)', 'Run month (3)']],
    ['Cell build', ['Membrane (3)', 'Membrane lot (3)']], ['Anode', count(SIDE('Anode'), [2, 3, 3, 2, 2, 3])], ['Cathode', count(SIDE('Cathode'), [3, 3, 3, 3, 3, 3])], ['Curve', ['Step (3)', 'Conditions (3)']]]);
  const fields = () => options(G).slice(1).map(([s, f]) => [s, f.length]);
  G.put([T1, T2, T3], 'fcdur_ocv');
  eq('a whole test has no step, nor conditions of its own', fields(), [['Sample', 3], ['Cell build', 2], ['Anode', 6], ['Cathode', 6]]);
  G.put([E1, E2], 'elx_pc');
  eq('an electrolyzer type has cells', options(G)[5], ['Curve', ['Cell (3)', 'Conditions (2)']]);
  G.put([], 'polcurve');
  eq('with no curves, no counts; none picked, only Group by shows', [options(G)[1], G.el('cmpGroupBar').classList.contains('on'), G.el('cmpGroupBy').value, plain(G.el('cmpNameHint'))],
    [['Sample', ['Test stand', 'Analysed by', 'Run month']], false, '', 'Click a sample’s name to rename it for the plots.']);
  G = load(page); G.put(FC);
  eq('with no sign-in, not by who analysed it', options(G)[1], ['Sample', ['Test stand (3)', 'Run month (3)']]);

  // ── ungrouped, as it was ──
  G = load(page, { me: ALEX }); G.put(FC);
  eq('ungrouped: a block a sample in the order added, no heading, nothing said of groups on the chart', [G.all('#cmpCurves .cmp-group').length, G.all('#cmpCurves .cmp-grp').map(e => plain(e.querySelector('.cmp-rename-target'))),
    G.all('[data-hot]').length, G.all('#cmpCurves [data-g]').length, G.all('#cmpChart [data-c]').length, G.run('GRP_NOW')], [0, ['S1-A', 'S1-B', 'S1-C', 'S1-D'], 0, 0, 0, null]);
  eq('its colours by the place of each', [G.all('#cmpCurves .cmp-sw').map(colour), lines(G).map(l => l[1])], [DARK.slice(0, 4), [0, 0, 1, 1, 2, 2, 3, 3, 3].map(i => DARK[i])]);

  // ── grouped: headings, what is under each, the bar ──
  by(G, 'stand');
  eq('by test stand: A to Z with numbers as numbers, Not recorded last, each sample under its own', legend(G),
    [['FCTS 2 2 samples · 4 curves ● ×', ['S1-A', 'S1-C']], ['FCTS 10 1 sample · 2 curves ● ×', ['S1-B']], ['Not recorded 1 sample · 3 curves ● ×', ['S1-D']]]);
  eq('the bar: the field, the switch on, Fold all; the hint says groups', [G.el('cmpGroupBar').classList.contains('on'), G.el('cmpGroupBy').value, G.el('cmpGroupColour').getAttribute('aria-checked'), G.el('cmpGroupColour').classList.contains('on'),
    plain(G.el('cmpGroupFold')), G.el('cmpGroupFold').disabled, plain(G.el('cmpNameHint'))], [true, 'stand', 'true', true, 'Fold all', false, 'Click a sample or group name to rename it.']);
  eq('what the colours say', plain(G.el('cmpTypes').querySelector('.cmp-hint')), 'Colour is the group, its shade the sample, dash is the step.');
  eq('Not recorded leans; the others do not', G.all('#cmpCurves .cmp-gh .nm').map(e => e.classList.contains('none')), [false, false, true]);
  const read = f => { by(G, f); return legend(G).map(([h, names]) => [h.replace(/ \d+ (sample|curve|test)s?.*$/, ''), names.join(' ')]); };
  eq('by who analysed it: the last who did, a claimer where nobody did, A to Z by name, you by yours', read('who'), [['Alex Kim', 'S1-A'], ['Dana Ortiz', 'S1-B'], ['J. Park', 'S1-C'], ['Not recorded', 'S1-D']]);
  eq('by run month, in order; one with no run date is not put under its analysis date', read('month'), [['November 2026', 'S1-C'], ['December 2026', 'S1-A S1-B'], ['Not recorded', 'S1-D']]);
  eq('by membrane', read('membrane'), [['BM-12', 'S1-C'], ['BM-15R', 'S1-A S1-B'], ['Not recorded', 'S1-D']]);
  eq('by its lot, numbers as numbers', read('membrane_lot'), [['ML-2', 'S1-A'], ['ML-10', 'S1-B'], ['Not recorded', 'S1-C S1-D']]);
  eq('by cathode loading, in the filter’s ranges', read('loading'), [['0.25–0.30 mg/cm²', 'S1-B'], ['0.40–0.45 mg/cm²', 'S1-A S1-C'], ['Not recorded', 'S1-D']]);
  eq('by cathode tape: none with a GDE before Not recorded', read('cathode_tape'), [['CT-41', 'S1-B'], ['None with a GDE', 'S1-A S1-C'], ['Not recorded', 'S1-D']]);
  eq('by anode type', read('anode_type'), [['GDL-C230', 'S1-A S1-B'], ['GDL-H14', 'S1-C'], ['Not recorded', 'S1-D']]);

  // ── by step and conditions ──
  by(G, 'step');
  eq('by step: a row a curve, its sample’s name in its step’s place; conditions beside the heading where all share them', legend(G),
    [['b5 80 °C · 100 % RH 4 curves ● ×', ['S1-A', 'S1-B', 'S1-C', 'S1-D']], ['b10 80 °C · 100 % RH 1 curve ● ×', ['S1-D']], ['c5 conditions differ 4 curves ● ×', ['S1-A', 'S1-B', 'S1-C', 'S1-D']]]);
  const rowsOf = i => G.all('#cmpCurves .cmp-group')[i].querySelectorAll('.cmp-strow').map(r => plain(r.querySelector('.cmp-scol1')));
  eq('…and where they do not, each row says its own', [rowsOf(0), rowsOf(2)], [['S1-A', 'S1-B', 'S1-C', 'S1-D'], ['S1-A 80 °C · 50 % RH', 'S1-B 80 °C · 50 % RH', 'S1-C 80 °C · 50 % RH', 'S1-D 80 °C · 55 % RH']]);
  eq('a row’s name and values are on a line that breaks where both have no room', [G.all('#cmpCurves .cmp-strow').every(r => r.querySelector('.cmp-gline .nm') && r.querySelector('.cmp-gline .cmp-scol2')), /\.cmp-gline \{[^}]*flex-wrap: wrap/.test(page)], [true, true]);
  eq('no sample’s block, no ⓘ, no handle', [G.all('#cmpCurves .cmp-grp').length, G.all('#cmpCurves .sd-i').length, G.all('#cmpCurves .cmp-handle').length], [0, 0, 0]);
  eq('each row’s line is as the chart draws it', G.all('#cmpCurves .cmp-strow').map(r => [r.dataset.hot.slice(1), r.querySelector('line').getAttribute('stroke'), r.querySelector('line').getAttribute('stroke-dasharray') || '']).sort(),
    lines(G).map(([c, s, d]) => [c.split('::')[0], s, d]).sort());
  G.run(`CMP_SERIES.set(cmpKey('K-S1-B', 'polcurve::b5'), null); cmpRender()`);
  eq('…a curve with no plot stored says so', rowsOf(0), ['S1-A', 'S1-B no plot data', 'S1-C', 'S1-D']);
  G.put(FC); by(G, 'cond');
  eq('by conditions, numbers as numbers: a row says its step', [heads(G), rowsOf(2)], [['80 °C · 50 % RH 3 curves ● ×', '80 °C · 55 % RH 1 curve ● ×', '80 °C · 100 % RH 5 curves ● ×'], ['S1-A b5', 'S1-B b5', 'S1-C b5', 'S1-D b5', 'S1-D b10']]);

  // ── colours ──
  const same = () => eq('every row of the legend is as its curve is drawn', rowsDrawn(G).map(String).sort(), lines(G).map(([, s, d]) => String([s, d])).sort());
  by(G, 'stand');
  const SH = G.run('GRP_SHADES');
  eq('on: a colour a group in the palette’s order, its samples shades of it from its own', squares(G), [[['#47b5ff'], ['#47b5ff', SH.dark[0][1]]], [['#f87171'], ['#f87171']], [['#4ade80'], ['#4ade80']]]);
  same();
  G.run('grpSetColour()');
  eq('off: no colour on a heading, each sample its own again', [squares(G), G.el('cmpGroupColour').getAttribute('aria-checked'), plain(G.el('cmpTypes').querySelector('.cmp-hint'))],
    [[[[], [DARK[0], DARK[2]]], [[], [DARK[1]]], [[], [DARK[3]]]], 'false', 'Colour is the sample, dash is the step.']);
  same();
  G.put(MANY); by(G, 'stand');
  eq('off, with nine samples in a group: the first eight are eight colours, and the ninth’s repeats as it does ungrouped', squares(G)[0][1], DARK.concat(DARK[0]));
  G.put([...MANY.slice(0, 8), MANY[9], MANY[8]]); by(G, 'stand');
  eq('…and one that would share a colour with another of its group is moved on: here the tenth sample, whose own is the second’s', [squares(G)[0][1].slice(0, 8), squares(G)[1][1]], [DARK, [DARK[0]]]);
  const PAIR = [MANY[0], ...MANY.slice(1, 8).map(r => ({ ...r, stand: 'FCTS 3' })), MANY[8]];
  G.put(PAIR); by(G, 'stand');
  eq('two of one group, eight places apart: the second takes the next colour free in the group', squares(G).map(x => x[1]), [[DARK[0], DARK[1]], DARK.slice(1, 8)]);
  same();
  // nine samples at b5, the first and the ninth, which would share a colour, at c5 too
  G.put(MANY.slice(0, 9).map((r, i) => ({ ...r, Data: [unit('polcurve', 'b5', WET), i % 8 ? null : unit('polcurve', 'c5', DRY)].filter(Boolean) }))); by(G, 'step');
  const own = i => G.all('#cmpCurves .cmp-group')[i].querySelectorAll('.cmp-strow').map(r => [r.dataset.hot.slice(4), DARK.indexOf(r.querySelector('line').getAttribute('stroke'))]);
  eq('off, by step: a sample one colour under every step, and in each another than the rest, up to eight', [own(0), own(1)], [[0, 1, 2, 3, 4, 5, 6, 7, 1].map((c, i) => ['0' + i, c]), [['00', 0], ['08', 1]]]);
  same();
  G.run('grpFoldAll()');
  eq('…folded, a step’s heading has its samples’ colours, in narrow bars where there are many', G.all('#cmpCurves .cmp-gsws').map(e => [e.children.map(colour).map(c => DARK.indexOf(c)), e.classList.contains('many')]), [[[0, 1, 2, 3, 4, 5, 6, 7], true], [[0, 1], false]]);
  G.run('grpFoldAll(); grpSetColour(); GRP.hue = {}');
  // 400 charts of twelve samples at one step and some of them at two more: where a step has a number for each, no two alike
  let seed = 7;
  const some = () => { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed < 0x40000000; }, twelve = [...'abcdefghijkl'];
  G.ctx.charts_ = Array.from({ length: 400 }, () => [{ keys: twelve }, { keys: twelve.filter(some) }, { keys: twelve.filter(some) }]); G.ctx.twelve_ = twelve;
  eq('twelve samples, some at two steps more: none alike in a step with a colour or a shade for each', [8, 9].map(n => G.run(`charts_.filter(gs => { const d = grpDeal(gs, twelve_, ${n}, k => ${n === 8 ? 'twelve_.indexOf(k)' : '0'});
    return gs.some(g => g.keys.length <= ${n} && new Set(g.keys.map(k => d.get(k))).size < g.keys.length); }).length`)), [0, 0]);
  G.put([...MANY, MANY[0]].map((r, i) => ({ ...r, bin_id: 'K-' + i, sample_name: 'M' + i, stand: 'FCTS 1' })));
  by(G, 'stand');
  eq('on, nine shades, then round again', squares(G)[0][1], [...SH.dark[0], SH.dark[0][0], SH.dark[0][1]]);
  G.put(FC); G.run('GRP.hue = {}'); by(G, 'step');
  const shadeOf = k => G.all('#cmpCurves .cmp-strow').filter(r => r.dataset.hot === 's' + k).map(r => SH.dark.map(h => h.indexOf(r.querySelector('line').getAttribute('stroke'))).find(x => x >= 0));
  eq('on, by step: a sample is one shade under every step', [shadeOf('K-S1-A'), shadeOf('K-S1-B'), shadeOf('K-S1-D')], [[0, 0], [1, 1], [3, 3, 3]]);
  const NINE = MANY.slice(0, 9).map((r, i) => ({ ...r, stand: 'FCTS ' + (i + 1) }));
  G.put(NINE); G.run('GRP.hue = {}'); by(G, 'stand');
  eq('on, the colours come round after eight groups', squares(G).map(x => x[0][0]), DARK.concat(DARK[0]));
  // a group's colour is its own from then on
  const hues = () => G.all('#cmpCurves .cmp-gh').map(h => [plain(h.querySelector('.nm')), DARK.indexOf(colour(h.querySelector('.cmp-sw')))]);
  const on = (name, stand, more) => run(name, stand, '2026-12-01', null, more);
  G.put([on('A', 'FCTS 2'), on('B', 'FCTS 5')]); G.run('GRP.hue = {}'); by(G, 'stand');
  const first = hues();
  G.put([on('A', 'FCTS 2'), on('B', 'FCTS 5'), on('C', 'FCTS 1')]);
  eq('a sample on a new stand takes the next colour, wherever it stands in the list; the rest keep theirs', [first, hues()], [[['FCTS 2', 0], ['FCTS 5', 1]], [['FCTS 1', 2], ['FCTS 2', 0], ['FCTS 5', 1]]]);
  G.put([on('A', 'FCTS 2', { Data: [] }), on('B', 'FCTS 5'), on('C', 'FCTS 1')], 'eis');
  eq('…on another chart type too, where the first has no curve', hues(), [['FCTS 1', 2], ['FCTS 5', 1]]);
  G.put([on('A', 'FCTS 2'), on('D', 'FCTS 3')]);
  eq('…one gone keeps its colour from a new one', hues(), [['FCTS 2', 0], ['FCTS 3', 3]]);
  G.put([on('B', 'FCTS 5'), on('D', 'FCTS 3')]);
  eq('…and has it when it is back', hues(), [['FCTS 3', 3], ['FCTS 5', 1]]);
  G.put([4, 6, 7, 8, 9].map(k => on('N' + k, 'FCTS ' + k)));
  eq('…until all eight are taken: then a new one takes that of one gone', hues(), [['FCTS 4', 4], ['FCTS 6', 5], ['FCTS 7', 6], ['FCTS 8', 7], ['FCTS 9', 0]]);
  G.put([on('A', 'FCTS 2'), on('N', 'FCTS 9')]);
  eq('…which has another once it is back, one not in use', hues(), [['FCTS 2', 1], ['FCTS 9', 0]]);
  const ten = Array.from({ length: 10 }, (_, i) => on('T' + i, 'FCTS ' + (i + 1))), places = () => hues().map(([, c]) => c);
  G.run('GRP.hue = {}'); G.put(ten);
  const all10 = places(); G.put(ten.filter((_, i) => i !== 4)); const nine = places(); G.put([0, 1, 8, 9].map(i => ten[i]));
  eq('ten groups share colours, two each at most; with fewer again no more share than must', [all10, nine, places()], [[0, 1, 2, 3, 4, 5, 6, 7, 0, 1], [0, 1, 2, 3, 5, 6, 7, 0, 4], [0, 1, 2, 4]]);
  const L = load(page, { me: ALEX, light: true }); L.put(FC); by(L, 'stand');
  eq('on the light surface, the darker shades', squares(L).map(x => x[0][0]), [0, 1, 2].map(i => SH.light[i][0]));
  const live = load(page, { me: ALEX }); live.put(FC); by(live, 'stand'); live.el('view-compare').classList.add('active');
  live.ctx.getComputedStyle = () => ({ getPropertyValue: k => (k === '--surface' ? '#ffffff' : '') }); live.media.on.forEach(f => f({}));
  eq('…and as the computer itself goes over to light', squares(live).map(x => x[0][0]), [0, 1, 2].map(i => SH.light[i][0]));
  eq('the shades: eight of nine, all different, the dark ones’ first the palette', [SH.dark.map(r => r[0]), ['dark', 'light'].map(k => [SH[k].length, SH[k].every(r => r.length === 9), new Set(SH[k].flat()).size])], [G.run('CMP_PAL'), [[8, true, 72], [8, true, 72]]]);
  const lum = h => { const [r, g, b] = [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16) / 255).map(c => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const contrast = (a, b) => { const [p, q] = [lum(a), lum(b)].sort((x, y) => y - x); return (p + 0.05) / (q + 0.05); };
  eq('…each 3:1 or more on its surface', [SH.dark.flat().filter(c => contrast(c, '#12171e') < 2.95), SH.light.flat().filter(c => contrast(c, '#ffffff') < 2.95)], [[], []]);

  // ── folding ──
  G.run('GRP.hue = {}'); G.put(FC); by(G, 'stand');
  const n = lines(G).length;
  press(G, head(G, 0).querySelector('[data-help="cmp.group.fold"]'));
  eq('folded: the heading alone, its curves still on the chart', [legend(G).map(([, x]) => x.length), head(G, 0).querySelector('.cmp-gfold').getAttribute('aria-expanded'), lines(G).length, plain(G.el('cmpGroupFold'))], [[0, 1, 1], 'false', n, 'Fold all']);
  eq('folded, with the switch on, its one colour', squares(G)[0][0], ['#47b5ff']);
  G.run('grpSetColour()');
  eq('folded, with the switch off, its samples’', squares(G)[0][0], [DARK[0], DARK[2]]);
  G.run('grpSetColour()');
  press(G, G.el('cmpGroupFold'));
  eq('Fold all: every one, and the button opens them', [legend(G).map(([, x]) => x.length), plain(G.el('cmpGroupFold'))], [[0, 0, 0], 'Open all']);
  by(G, 'membrane');
  eq('a fold belongs to its field', [legend(G).map(([, x]) => x.length), plain(G.el('cmpGroupFold'))], [[1, 2, 1], 'Fold all']);
  by(G, 'stand'); press(G, G.el('cmpGroupFold'));
  eq('Open all', [legend(G).map(([, x]) => x.length), plain(G.el('cmpGroupFold'))], [[2, 1, 1], 'Fold all']);
  const fold = head(G, 1).querySelector('.cmp-gfold'); fold.focus(); press(G, fold);
  eq('the keyboard stays on the button pressed', [G.doc.activeElement === head(G, 1).querySelector('.cmp-gfold'), G.doc.scrolledTo === null], [true, true]);
  press(G, head(G, 1).querySelector('.cmp-gfold'));

  // ── hiding and removing ──
  const eye = i => head(G, i).querySelector('[data-help="cmp.group.toggle"]');
  press(G, eye(0));
  eq('●: every curve of the group off the chart, its rows and its name dimmed, the rest as they were', [lines(G).length, G.all('#cmpCurves .cmp-strow').map(r => r.classList.contains('off') ? 1 : 0).join(''), plain(eye(0)), head(G, 0).classList.contains('off'), eye(0).getAttribute('aria-label')],
    [n - 4, '111100000', '○', true, 'Show every curve of FCTS 2']);
  G.run(`cmpToggleStep('K-S1-A', 'b5')`);
  eq('one of them shown again: the group is no longer hidden', [plain(eye(0)), lines(G).length], ['●', n - 3]);
  press(G, eye(0));
  eq('● with some shown hides them all', [plain(eye(0)), lines(G).length], ['○', n - 4]);
  press(G, eye(0));
  eq('○ shows them all', [plain(eye(0)), lines(G).length, eye(0).getAttribute('aria-label')], ['●', n, 'Hide every curve of FCTS 2']);
  press(G, head(G, 0).querySelector('[data-help="cmp.group.x"]'));
  eq('×: its samples off the chart', [heads(G), G.run('[...CMP_SEL.keys()]')], [['FCTS 10 1 sample · 2 curves ● ×', 'Not recorded 1 sample · 3 curves ● ×'], ['K-S1-B', 'K-S1-D']]);
  G.put(FC); by(G, 'step'); press(G, head(G, 0).querySelector('[data-help="cmp.group.x"]'));
  eq('× by step: that step’s curves only', [heads(G).map(h => h.split(' ')[0]), G.run('[...CMP_SEL].map(([k, s]) => [k, [...s]])')], [['b10', 'c5'], [['K-S1-A', ['c5']], ['K-S1-B', ['c5']], ['K-S1-C', ['c5']], ['K-S1-D', ['c5', 'b10']]]]);
  G.put(FC, 'polcurve', [[S.a, ['b5']], [S.b, ['b5', 'c5']]]); by(G, 'step'); press(G, head(G, 0).querySelector('[data-help="cmp.group.x"]'));
  eq('…and a sample left with none is off the chart', G.run('[...CMP_SEL.keys()]'), ['K-S1-B']);

  // ── names typed over ──
  G.put(FC); by(G, 'stand');
  const nameOf = i => head(G, i).querySelector('.cmp-rename-target'), field = () => G.all('#cmpCurves .cmp-rename');
  const type = (el, text) => { G.ctx.at_ = el; el.value = text; G.run(`(function () { ${el.getAttribute('oninput')} }).call(at_)`); };
  const leave = el => { G.ctx.at_ = el; G.run(`(function () { ${el.getAttribute('onblur')} }).call(at_)`); };
  const keyed = (el, key, shift) => { const was = el.blur; el.blur = () => leave(el); G.ctx.at_ = el; G.ctx.event = { key, shiftKey: !!shift, target: el, preventDefault() {} }; G.run(`(function () { ${el.getAttribute('onkeydown')} }).call(at_)`); el.blur = was; };
  press(G, nameOf(0));
  eq('clicked: one field, with the name in it, all selected, the heading not dragged meanwhile', [field().length, field()[0].value, field()[0].selectionStart, field()[0].selectionEnd, field()[0].getAttribute('aria-label'), head(G, 0).getAttribute('draggable'), G.doc.activeElement === field()[0]],
    [1, 'FCTS 2', 0, 6, 'Name shown for FCTS 2', 'false', true]);
  type(field()[0], 'Reference <stand>'); G.run('cmpRender()');
  eq('drawn again while it is typed, what is typed stays', field()[0].value, 'Reference <stand>');
  keyed(field()[0], 'Enter');
  eq('Enter: the heading has it, the stored one beside it, the group where it was; the keyboard back on the name', [heads(G), nameOf(0) === G.doc.activeElement, G.run('GRP_EDIT')],
    [['Reference <stand> ↺ FCTS 2 2 samples · 4 curves ● ×', 'FCTS 10 1 sample · 2 curves ● ×', 'Not recorded 1 sample · 3 curves ● ×'], true, null]);
  eq('…as text, never markup', G.all('#cmpCurves stand').length, 0);
  press(G, nameOf(1)); type(field()[0], 'nonsense'); keyed(field()[0], 'Escape');
  eq('Escape leaves the name it had', [heads(G)[1], G.doc.activeElement === nameOf(1)], ['FCTS 10 1 sample · 2 curves ● ×', true]);
  press(G, nameOf(1)); type(field()[0], '  New stand '); leave(field()[0]);
  eq('left by a press: kept, its ends trimmed', [heads(G)[1], G.run('CMP_GNAME.polcurve.stand')['FCTS 10']], ['New stand ↺ FCTS 10 1 sample · 2 curves ● ×', 'New stand']);
  press(G, nameOf(2)); type(field()[0], 'Unknown'); keyed(field()[0], 'Tab', true);
  const at = () => [G.doc.activeElement.dataset.k || 'group ' + G.doc.activeElement.dataset.g];
  eq('Not recorded can be named too, and then does not lean; Shift+Tab goes on to the name before, a sample’s', [heads(G)[2], nameOf(2).classList.contains('none'), at()], ['Unknown ↺ Not recorded 1 sample · 3 curves ● ×', false, ['K-S1-B']]);
  G.all('#cmpCurves .cmp-rename-target').find(b => b.dataset.k === 'K-S1-B').focus(); press(G, G.doc.activeElement); keyed(field()[0], 'Tab');
  eq('Tab from a sample’s goes on to the next group’s', at(), ['group 2']);
  press(G, nameOf(1)); type(field()[0], '  '); keyed(field()[0], 'Enter');
  eq('emptied: the stored name again, none of its own kept', [heads(G)[1], 'FCTS 10' in G.run('CMP_GNAME.polcurve.stand')], ['FCTS 10 1 sample · 2 curves ● ×', false]);
  press(G, nameOf(1)); type(field()[0], 'FCTS 10'); keyed(field()[0], 'Enter');
  eq('the stored name typed back is no name of its own', [heads(G)[1], G.run('CMP_GNAME.polcurve.stand')], ['FCTS 10 1 sample · 2 curves ● ×', { 'FCTS 2': 'Reference <stand>', '': 'Unknown' }]);
  press(G, head(G, 0).querySelector('[data-help="cmp.group.restore"]'));
  eq('↺ brings the stored one back, the keyboard on it', [heads(G)[0], G.doc.activeElement === nameOf(0)], ['FCTS 2 2 samples · 4 curves ● ×', true]);
  G.run(`grpSetName('FCTS 2', 'Ref'); grpSetName('FCTS 10', 'Ref')`);
  eq('two groups given one name stay two', heads(G).slice(0, 2), ['Ref ↺ FCTS 2 2 samples · 4 curves ● ×', 'Ref ↺ FCTS 10 1 sample · 2 curves ● ×']);
  by(G, 'membrane');
  eq('a name belongs to its field…', heads(G).some(h => h.includes('Ref')), false);
  by(G, 'stand'); G.run(`cmpSetType('eis')`);
  eq('…and to its chart type', heads(G).some(h => h.includes('Ref')), false);
  G.run(`cmpSetType('polcurve')`);
  eq('…and is there again when both are', heads(G)[0].slice(0, 5), 'Ref ↺');
  G.run(`grpRename(0); cmpSetType('eis')`);
  eq('another type opens with no field being typed in', field().length, 0);
  G.run(`cmpSetType('polcurve'); grpRename(0)`); by(G, 'membrane');
  eq('…and so does another field', [field().length, G.run('GRP_EDIT')], [0, null]);
  // a sample's name where it has a row a step
  G.put(FC); by(G, 'step');
  const rowName = i => G.all('#cmpCurves .cmp-gcurves .cmp-rename-target')[i];
  press(G, rowName(5));
  eq('by step, a sample’s name is typed over in the row clicked alone', [field().length, G.all('#cmpCurves .cmp-strow').findIndex(r => r.querySelector('.cmp-rename')), field()[0].value], [1, 5, 'S1-A']);
  type(field()[0], 'Control'); keyed(field()[0], 'Enter');
  eq('…and shows on all of them, the keyboard back on that row', [G.all('#cmpCurves .cmp-gcurves .cmp-rename-target').filter(b => plain(b) === 'Control').length, G.doc.activeElement === rowName(5)], [2, true]);
  G.run(`cmpSetAlias('K-S1-A', '')`);

  // ── dragging ──
  G.run('CMP_GNAME = {}; GRP.hue = {}'); G.put(FC); by(G, 'stand');
  const drag = (over, where) => ({ currentTarget: over, clientY: where === 'top' ? 101 : 129, relatedTarget: null, preventDefault() { this.held = true; }, dataTransfer: { setData() {} } });
  const groupAt = i => G.all('#cmpCurves .cmp-group')[i], call = (fn, ev, x) => { G.ctx.ev_ = ev; G.ctx.x_ = x; G.run(`${fn}(ev_, x_)`); return !!ev.held; };
  const start = i => call('grpDragStart', drag(head(G, i)), i);
  start(2);
  eq('dragged over itself, nothing', call('grpDragOver', drag(groupAt(2), 'top'), 2), false);
  eq('over the first’s upper half: it would land before it', [call('grpDragOver', drag(groupAt(0), 'top'), 0), groupAt(0).classList.contains('drop-above'), groupAt(2).classList.contains('dragging')], [true, true, true]);
  call('grpDragDrop', drag(groupAt(0)), 0);
  eq('let go: there, its colour with it', [heads(G).map(h => h.split(' ').slice(0, 2).join(' ')), squares(G).map(x => x[0][0]), G.all('.drop-above').length], [['Not recorded', 'FCTS 2', 'FCTS 10'], [DARK[2], DARK[0], DARK[1]], 0]);
  start(0); call('grpDragOver', drag(groupAt(2), 'bottom'), 2); call('grpDragDrop', drag(groupAt(2)), 2);
  eq('after the last', heads(G).map(h => h.split(' ').slice(0, 2).join(' ')), ['FCTS 2', 'FCTS 10', 'Not recorded']);
  start(1); call('grpDragOver', drag(groupAt(0), 'top'), 0); call('grpDragDrop', drag(groupAt(0)), 0);
  G.put([...FC, { ...S.a, bin_id: 'K-new', sample_name: 'S9', stand: 'FCTS 1' }]);
  eq('a group new since then goes after those, before a Not recorded that was last', heads(G).map(h => h.split(' ').slice(0, 2).join(' ')), ['FCTS 10', 'FCTS 2', 'FCTS 1', 'Not recorded']);
  // the order dragged on one chart, then on another with not all of them
  const four = [run('W', 'FCTS 1', '2026-12-01'), run('X', 'FCTS 2', '2026-12-01'), run('Y', 'FCTS 3', '2026-12-01'), run('Z', 'Rig 9', '2026-12-01')], names4 = () => heads(G).map(h => h.split(' ').slice(0, 2).join(' '));
  G.run('GRP.order = {}'); G.put(four); start(3); call('grpDragOver', drag(groupAt(1), 'top'), 1); call('grpDragDrop', drag(groupAt(1)), 1);
  const was4 = names4(); G.put([four[1], four[0]]); start(1); call('grpDragOver', drag(groupAt(0), 'top'), 0); call('grpDragDrop', drag(groupAt(0)), 0);
  const two = names4(); G.put(four);
  eq('a heading dragged where some groups have no curve: those keep their places', [was4, two, names4()], [['FCTS 1', 'Rig 9', 'FCTS 2', 'FCTS 3'], ['FCTS 2', 'FCTS 1'], ['FCTS 2', 'FCTS 1', 'Rig 9', 'FCTS 3']]);
  // …the first drag of all made where most of them have no curve, and Not recorded among those
  const only = { Data: [unit('polcurve', 'b5', WET)] }, more = [four[0], four[1], ...[four[2], four[3], run('V', '', '2026-12-01'), run('U', 'FCTS 0', '2026-12-01')].map(r => ({ ...r, ...only }))];
  G.run('GRP.order = {}'); G.put(more, 'eis', more.map(r => [r, ['b5']])); start(1); call('grpDragOver', drag(groupAt(0), 'top'), 0); call('grpDragDrop', drag(groupAt(0)), 0);
  G.run(`cmpSetType('polcurve'); CMP_SEL = new Map(_viewRuns.map(r => [runKey(r), new Set(['b5'])])); cmpRender()`);
  eq('…whichever chart it is dragged on, Not recorded last still', names4(), ['FCTS 0', 'FCTS 2', 'FCTS 1', 'FCTS 3', 'Rig 9', 'Not recorded']);
  G.run(`GRP.order = { stand: ['FCTS 10', 'FCTS 2', ''] }`);
  G.put(FC);
  const marks = () => G.all('#cmpCurves .cmp-group').map(e => ['dragging', 'drop-above', 'drop-below'].filter(c => e.classList.contains(c)).join(' '));
  start(0); call('grpDragOver', drag(groupAt(2), 'bottom'), 2);
  eq('dragged over the last’s lower half, and off it again', [marks(), (call('grpDragLeave', drag(groupAt(2))), marks())], [['dragging', '', 'drop-below'], ['dragging', '', '']]);
  call('grpDragOver', drag(groupAt(1), 'top'), 1); G.run('grpDragEnd()');
  eq('…let go nowhere: no mark left, nothing moved', [marks(), heads(G).map(h => h.split(' ').slice(0, 2).join(' ')), call('grpDragOver', drag(groupAt(0), 'top'), 0)], [['', '', ''], ['FCTS 10', 'FCTS 2', 'Not recorded'], false]);
  const block = k => G.all('#cmpCurves .cmp-grp').find(e => e.dataset.cmpkey === k), handle = () => G.all('#cmpCurves .cmp-handle')[0].getAttribute('title');
  eq('what a sample’s handle says it does', [handle(), (G.run('grpSetColour()'), handle()), (G.run('grpSetColour()'), by(G, ''), handle()), by(G, 'stand')],
    ['Drag to reorder within its group — order sets the shade', 'Drag to reorder within its group — order sets the colour', 'Drag to reorder — order sets the colour', null]);
  call('cmpDragStart', drag(block('K-S1-C')), 'K-S1-C');
  eq('a sample is dragged within its group, not onto another’s', [call('cmpDragOver', drag(block('K-S1-A'), 'top'), 'K-S1-A'), call('cmpDragOver', drag(block('K-S1-B'), 'top'), 'K-S1-B'), call('grpDragOver', drag(groupAt(0), 'top'), 0)], [true, false, false]);
  call('cmpDrop', drag(block('K-S1-A')), 'K-S1-A');
  eq('…and lands there', legend(G)[1][1], ['S1-C', 'S1-A']);
  by(G, ''); call('cmpDragStart', drag(block('K-S1-A')), 'K-S1-A');
  eq('ungrouped, a sample goes anywhere, as before', call('cmpDragOver', drag(block('K-S1-B'), 'top'), 'K-S1-B'), true);
  G.run('cmpDragEnd()');

  // ── pointing ──
  G.put(FC); G.run('GRP.order = {}'); by(G, 'stand');
  const lit = () => G.all('#cmpChart .lit').filter(e => e.classList.contains('ln')).map(e => e.dataset.c), faded = () => G.el('cmpChart').querySelector('svg').classList.contains('pointed');
  G.doc.fire('mouseover', nameOf(0));
  eq('a heading pointed at: its curves lit, the rest faded', [lit(), faded()], [['K-S1-A::b5', 'K-S1-A::c5', 'K-S1-C::b5', 'K-S1-C::c5'], true]);
  G.doc.fire('mouseover', block('K-S1-C').querySelector('.cmp-strow'));
  eq('a sample: its own', lit(), ['K-S1-C::b5', 'K-S1-C::c5']);
  G.run('cmpRender()');
  eq('drawn again, still', [lit(), faded()], [['K-S1-C::b5', 'K-S1-C::c5'], true]);
  G.doc.fire('mouseover', G.el('cmpChart'));
  eq('pointing elsewhere: nothing faded', [lit(), faded()], [[], false]);
  press(G, eye(0)); G.doc.fire('mouseover', nameOf(0));
  eq('a group with nothing drawn fades nothing', faded(), false);
  press(G, eye(0));
  const foldAt = head(G, 1).querySelector('.cmp-gfold'); foldAt.focusVisible = true; G.doc.fire('focusin', foldAt);
  eq('reached by the keyboard, as pointed at', lit(), ['K-S1-B::b5', 'K-S1-B::c5']);
  const other = head(G, 0).querySelector('.cmp-gfold'); G.doc.fire('focusin', other);
  eq('…not by a press', lit(), ['K-S1-B::b5', 'K-S1-B::c5']);
  G.doc.root.on.mouseleave({});
  eq('the pointer out of the window: nothing faded', faded(), false);
  by(G, 'step'); G.doc.fire('mouseover', G.all('#cmpCurves .cmp-gcurves .cmp-strow')[0]);
  eq('by step, a row lights its sample’s curves under every step', lit(), ['K-S1-A::b5', 'K-S1-A::c5']);
  G.doc.fire('mouseover', nameOf(2));
  eq('…and a heading that step’s', lit(), ['K-S1-A::c5', 'K-S1-B::c5', 'K-S1-C::c5', 'K-S1-D::c5']);
  G.doc.fire('mouseover', G.doc.body); by(G, '');
  G.doc.fire('mouseover', block('K-S1-A'));
  eq('ungrouped, pointing does nothing', faded(), false);

  const parts = (type, runs) => { G.put(runs, type); by(G, 'stand'); G.doc.fire('mouseover', nameOf(0));
    return ['ln', 'dot'].map(c => G.all('#cmpChart .' + c)).map(all => [all.length, all.filter(e => e.classList.contains('lit')).length]); };
  eq('activation: both its panels’ lines', parts('activation', FC.map(r => ({ ...r, Data: [unit('activation', 'b1', WET), unit('activation', 'b2', WET)] })))[0], [16, 8]);
  G.run(`note_ = cmpActNote; cmpActNote = k => (k === 'K-S1-B' ? 'not held at 0.5 V' : '')`); by(G, 'step');
  eq('…a step’s row says why its curve is not drawn', rowsOf(0), ['S1-A', 'S1-B not held at 0.5 V', 'S1-C', 'S1-D']);
  G.run('cmpActNote = note_');
  eq('a test’s points with its lines', parts('fcdur_hfr', [T1, T2, T3]), [[3, 2], [9, 6]]);
  G.put([E1, E2], 'elx_pc'); G.run(`CMP_OPT.ecyc = 'all'; cmpRender()`); by(G, 'step'); G.doc.fire('mouseover', nameOf(0));
  eq('every cycle drawn: the faint ones too', [G.all('#cmpChart .faint').length, G.all('#cmpChart .faint').filter(e => e.classList.contains('lit')).length, lit().length], [4, 2, 4]);
  G.run(`CMP_OPT.ecyc = 'last'`); G.doc.fire('mouseover', G.doc.body);

  // ── a statistical curve stays on top ──
  G.put(FC); by(G, 'stand');
  G.run(`CMP_STATS = [{ name: 'Mean', ids: ['K-S1-A::b5', 'K-S1-B::b5'], axis: 'y', spread: 'sd', style: 'band', members: true, visible: true, type: 'polcurve' }]; cmpRender()`);
  eq('a statistical curve is over the groups, in none', [G.el('cmpCurves').children.map(e => e.className.split(' ').slice(0, 2).join(' '))], [['cmp-grp stat', 'cmp-group', 'cmp-group', 'cmp-group']]);
  eq('…and in an exported image too', G.run('cmpExportRows()').slice(0, 2).map(r => [!!r.head, r.name]), [[false, 'Mean'], [true, 'FCTS 2']]);
  G.run('CMP_STATS = []; cmpRender()');

  // ── an exported image, and what the server is told ──
  G.run('GRP.hue = {}');
  G.run(`grpSetName('FCTS 2', 'Reference'); cmpToggleStep('K-S1-B', 'b5'); cmpToggleStep('K-S1-B', 'c5'); cmpToggleStep('K-S1-C', 'c5'); grpFold(0)`);
  const shown = () => G.run('cmpExportRows()').map(r => (r.head ? ['# ' + r.name, r.color, r.note] : [r.name, r.color, r.note]));
  eq('the image’s rows: under the headings as they read, one folded too, a hidden curve and a group of none left out', shown(),
    [['# Reference', '#47b5ff', '2 samples'], ['S1-A', '#47b5ff', 'b5 · 80 °C · 100 % RH'], ['S1-A', '#47b5ff', 'c5 · 80 °C · 50 % RH'], ['S1-C', SH.dark[0][1], 'b5 · 80 °C · 100 % RH'],
     ['# Not recorded', '#4ade80', '1 sample'], ['S1-D', '#4ade80', 'b5 · 80 °C · 100 % RH'], ['S1-D', '#4ade80', 'c5 · 80 °C · 55 % RH'], ['S1-D', '#4ade80', 'b10 · 80 °C · 100 % RH']]);
  eq('…and its word on it', G.run('grpBits()'), ['grouped by test stand']);
  eq('what the server is told of a curve: the field, the name as read and as stored, the colour’s place', [G.run(`grpSent('K-S1-C::b5')`), G.run(`grpSent('K-S1-D::b5')`), G.run(`grpSent('K-none')`)],
    [{ group: { by: 'Test stand', place: 0, name: 'Reference', stored: 'FCTS 2', hue: 0 } }, { group: { by: 'Test stand', place: 2, name: 'Not recorded', stored: 'Not recorded', hue: 2 } }, {}]);
  eq('curves are sent in the legend’s order', G.run(`grpSorted(cmpSelected(), u => cmpCurveId(u.key, u.step)).map(u => u.key.slice(5) + u.step)`), ['Ab5', 'Ac5', 'Cb5', 'Cc5', 'Bb5', 'Bc5', 'Db5', 'Dc5', 'Db10']);
  G.run('grpSetColour()');
  eq('with the switch off: no colour on a heading, none sent', [shown()[0], G.run(`grpSent('K-S1-C::b5')`)], [['# Reference', '', '2 samples'], { group: { by: 'Test stand', place: 0, name: 'Reference', stored: 'FCTS 2' } }]);
  // the image itself: read off what its writer is given
  G.run('grpSetColour()');
  const image = () => { G.run('cmpSvgToPng(1)'); const all = G.ctx.image.children, texts = all.filter(e => e.tagName === 'TEXT').map(e => [Number(e.getAttribute('y')), e.getAttribute('font-weight') || '', plain(e)]);
    return { height: Number(G.ctx.image.getAttribute('height')), texts, rects: all.filter(e => e.tagName === 'RECT').map(e => e.getAttribute('fill')), svg: G.ctx.image }; };
  G.doc.fire('mouseover', nameOf(0));
  const pointed = faded(), im = image(), at0 = im.texts.findIndex(t => t[2] === 'Curve'), rowsAt = im.texts.slice(at0 + 1).filter(t => /^[A-Za-z].*(sample|b5|c5|b10)/.test(t[2])), y0 = im.texts[at0][0] + 6;
  eq('drawn with a heading pointed at: nothing on it faded, before or after', [pointed, im.svg.querySelectorAll('.lit').length, faded()], [true, 0, false]);
  eq('each heading in bold over its curves, the curves counted without them', [im.texts[1][2].split(' · ').slice(0, 2), rowsAt.map(t => (t[1] ? '# ' : '') + t[2].split(' · ')[0])],
    [['6 curves', 'grouped by test stand'], ['# Reference 2 samples', 'S1-A b5', 'S1-A c5', 'S1-C b5', '# Not recorded 1 sample', 'S1-D b5', 'S1-D c5', 'S1-D b10']]);
  eq('…each with its room, the image as tall as they need', [rowsAt.map(t => t[0] - y0), im.height - rowsAt[7][0]], [[30, 58, 84, 110, 140, 168, 194, 220], 13]);
  eq('…and its colour beside it', im.rects.slice(-2), [SH.dark[0][0], SH.dark[2][0]]);
  G.run(`grpSetName('FCTS 2', 'x'.repeat(400))`);
  eq('a long name cut to the width', (/^(x+)…/.exec(image().texts.map(t => t[2]).find(t => /^xxx/.test(t))) || [])[1].length < 200, true);
  G.run(`grpSetName('FCTS 2', 'Reference'); grpSetColour()`);
  G.run('grpSetColour()'); by(G, 'step');
  eq('by step, a heading counts its curves', shown().filter(r => r[0][0] === '#'), [['# b5', '#47b5ff', '3 curves'], ['# b10', '#f87171', '1 curve'], ['# c5', '#4ade80', '2 curves']]);
  by(G, 'who');
  eq('the word for who', G.run('grpBits()'), ['grouped by who analysed it']);
  by(G, 'anode_tape_lot');
  eq('…and for a field of the build', G.run('grpBits()'), ['grouped by anode tape lot']);
  by(G, '');
  eq('ungrouped: no headings, nothing sent, the order as it was', [shown().length, shown().some(r => r[0][0] === '#'), G.run('grpBits()'), G.run(`grpSent('K-S1-A::b5')`), G.run(`grpSorted(cmpSelected(), u => u.key).map(u => u.key.slice(5)).join('')`)], [6, false, [], {}, 'AABBCCDDD']);

  // ── what Export posts ──
  G.put(FC); G.run('GRP = { by: "stand", colour: true, order: {}, fold: {}, hue: {} }; cmpRender()');
  let sent = null;
  G.ctx.fetch = (url, o) => { if (o && /compare/.test(url)) sent = JSON.parse(o.body); return new Promise(() => {}); };
  G.run('cmpDownloadPng = async () => true; exportComparison()'); await tick();
  eq('Export posts each curve with its heading, in the legend’s order', sent && sent.selections.map(s => [s.key.slice(5), s.label, s.group && s.group.name, s.group && s.group.hue]),
    [['A', 'S1-A b5', 'Reference', 0], ['A', 'S1-A c5', 'Reference', 0], ['C', 'S1-C b5', 'Reference', 0], ['C', 'S1-C c5', 'Reference', 0], ['B', 'S1-B b5', 'FCTS 10', 1], ['B', 'S1-B c5', 'FCTS 10', 1],
     ['D', 'S1-D b5', 'Not recorded', 2], ['D', 'S1-D c5', 'Not recorded', 2], ['D', 'S1-D b10', 'Not recorded', 2]]);
  by(G, ''); G.run('exportComparison()'); await tick();
  eq('…ungrouped, with none, in the order added', sent.selections.map(s => [s.key.slice(5), 'group' in s]), 'AABBCCDDD'.split('').map(k => [k, false]));

  // ── a chart type without the field ──
  G = load(page, { me: ALEX }); G.put([...FC, T1, T2, T3], 'polcurve', FC.map(r => [r, null])); by(G, 'step');
  G.run(`T_ = [${[T1, T2, T3].map(r => `'${r.bin_id}'`)}]; cmpSetType('fcdur_ocv'); CMP_SEL = new Map(T_.map(k => [k, new Set(['test'])])); cmpRender()`);
  eq('a type with no steps is not grouped by them', [G.el('cmpGroupBy').value, G.all('#cmpCurves .cmp-group').length, G.all('#cmpCurves .cmp-grp').length], ['', 0, 3]);
  G.run(`cmpSetType('polcurve'); CMP_SEL = new Map(runsOf_.map(k => [k, new Set(['b5'])])); cmpRender()`.replace('runsOf_', JSON.stringify(FC.map(r => r.bin_id))));
  eq('…and back on one with them, it is again', [G.el('cmpGroupBy').value, heads(G)], ['step', ['b5 80 °C · 100 % RH 4 curves ● ×']]);
  G.put([T1, T2, T3], 'fcdur_ocv'); by(G, 'stand');
  eq('whole tests under their stands, counted as tests, every series of one in its shade', [legend(G), lines(G).map(l => l.slice(0, 2)), plain(G.el('cmpTypes').querySelector('.cmp-hint'))],
    [[['FCTS 1 2 tests ● ×', ['T-1', 'T-3']], ['FCTS 2 1 test ● ×', ['T-2']]], [['K-T-1::test', DARK[0]], ['K-T-1::test', DARK[0]], ['K-T-2::test', DARK[1]], ['K-T-2::test', DARK[1]], ['K-T-3::test', SH.dark[0][1]], ['K-T-3::test', SH.dark[0][1]]],
     'Colour is the group, its shade the sample, dash is the series.']);
  eq('…an image’s headings count them as tests', G.run('cmpExportRows()').filter(r => r.head).map(r => r.note), ['2 tests', '1 test']);
  G.run(`cmpToggleBand('K-T-3', 'test')`); G.doc.fire('mouseover', block('K-T-3'));
  eq('a test’s high–low band is its curve’s: in its shade, and lit with it', G.all('#cmpChart .band').map(e => [e.dataset.c, e.getAttribute('fill'), e.classList.contains('lit')]), [['K-T-3::test', SH.dark[0][1], true]]);
  G.put([E1, E2], 'elx_pc'); by(G, 'step');
  eq('electrolyzer curves by cell, one with none after those named', [heads(G), plain(G.el('cmpTypes').querySelector('.cmp-hint'))], [['a1 conditions differ 2 curves ● ×', 'b1 80 °C · 30 barg 1 curve ● ×', '(no cell) 80 °C · 3 barg 1 curve ● ×'], 'Colour is the group, its shade the sample, dash is the cell.']);
  eq('…each row its conditions and cycle on its second line', G.all('#cmpCurves .cmp-sline').map(plain), ['80 °C · 30 barg · cycle 2 of 2', '80 °C · 3 barg · cycle 2 of 2', '80 °C · 30 barg · cycle 2 of 2', '80 °C · 3 barg · cycle 2 of 2']);
  by(G, 'cond');
  eq('…by conditions, which the heading says already', G.all('#cmpCurves .cmp-sline').map(plain), ['cycle 2 of 2', 'cycle 2 of 2', 'cycle 2 of 2', 'cycle 2 of 2']);

  // ── anything a name can hold ──
  G.put([HOSTILE, S.a]); by(G, 'stand');
  eq('a stand’s and a sample’s name are text everywhere', [heads(G)[1], legend(G)[1][1], G.all('#cmpCurves i').length + G.all('#cmpCurves b').length, G.all('#cmpGroupBar i').length], ['FCTS 2 & <i>"co"</i> 1 sample · 2 curves ● ×', ['H"1\'<b>'], 0, 0]);
  G.doc.fire('mouseover', block('K-H"1\'<b>'));
  eq('…and found again by it', lit().length, 2);
  by(G, 'membrane');
  eq('a group called as an object’s own parts are has no name or fold of its own', [heads(G)[1], legend(G)[1][1].length], ['constructor 1 sample · 2 curves ● ×', 1]);
  G.run(`grpSetName('constructor', 'Odd'); grpFold(1)`);
  eq('…until it is given them', [heads(G)[1], legend(G)[1][1].length], ['Odd ↺ constructor 1 sample · 2 curves ● ×', 0]);
  G.put([run('P', '__proto__', '2026-12-01'), S.a]); by(G, 'stand'); G.run(`grpFoldAll(); grpSetName('__proto__', 'Proto')`);
  eq('…"__proto__" too: folded, named, its colour its own', [heads(G)[0], legend(G).map(([, x]) => x.length), plain(G.el('cmpGroupFold')), new Set(squares(G).map(x => x[0][0])).size], ['Proto ↺ __proto__ 1 sample · 2 curves ● ×', [0, 0], 'Open all', 2]);

  views(page);
  await custom(page);
}

// What a saved view keeps, and what it brings back.
function views(page) {
  const G = load(page, { me: ALEX }); G.run(`GRP.hue = { stand: { 'FCTS 2': 4 } }`); G.put(FC); by(G, 'stand');
  const colours = () => G.run('GRP_NOW.groups.map(g => [g.text, g.hue])');
  eq('a group’s colour kept, the others the first ones free', colours(), [['FCTS 2', 4], ['FCTS 10', 0], ['Not recorded', 1]]);
  G.run(`GRP.hue = { stand: { 'FCTS 2': 4, 'FCTS 10': 1, '': 2 } }; cmpRender()`);
  G.run(`grpSetName('FCTS 2', 'Reference'); grpFold(1); grpSetColour(); GRP = { ...GRP, order: { stand: ['', 'FCTS 10', 'FCTS 2'] } }; cmpRender()`);
  const now = () => [heads(G), legend(G).map(([, x]) => x.length), G.el('cmpGroupBy').value, G.el('cmpGroupColour').getAttribute('aria-checked')], was = now();
  G.ctx.answer = 'Mine'; G.run('cmpSaveView()');
  G.run(`GRP.hue = {}; grpSetName('FCTS 2', 'Other'); grpSetBy('membrane'); grpSetName('BM-12', 'Thin'); grpSetColour(); grpFoldAll(); GRP.order = {}; cmpRender()`);
  G.run(`cmpLoadView('Mine')`);
  eq('a view opened: grouped as it was saved, its names, folds, order and the switch', now(), was);
  eq('…in the colours it was saved with', colours(), [['Not recorded', 2], ['FCTS 10', 1], ['FCTS 2', 4]]);
  eq('…and no name given since on its type', G.run('CMP_GNAME.polcurve'), { stand: { 'FCTS 2': 'Reference' } });
  const saved = JSON.parse(G.kept.cmpSavedViews).Mine.group;
  eq('what it keeps', saved, { by: 'stand', colour: false, fold: { stand: { 'FCTS 10': true } }, order: { stand: ['', 'FCTS 10', 'FCTS 2'] }, hue: { stand: { '': 2, 'FCTS 10': 1, 'FCTS 2': 4 } }, names: { stand: { 'FCTS 2': 'Reference' } } });
  const store = edit => { const v = JSON.parse(G.kept.cmpSavedViews); edit(v.Mine); G.kept.cmpSavedViews = JSON.stringify(v); G.run(`cmpLoadView('Mine')`); };
  G.run(`CMP_GNAME = { ...CMP_GNAME, eis: { stand: { 'FCTS 2': 'On EIS' } } }`);
  store(v => { delete v.group; });
  eq('one saved before groups opens with none, the switch as it is, its type’s names gone and another type’s kept', [G.el('cmpGroupBy').value, G.all('#cmpCurves .cmp-group').length, G.run('GRP.colour'), G.run('CMP_GNAME')], ['', 0, false, { eis: { stand: { 'FCTS 2': 'On EIS' } } }]);
  store(v => { v.group = { by: 'stand' }; });
  eq('one with only the field: the switch on', [G.el('cmpGroupBy').value, G.run('GRP')], ['stand', { by: 'stand', colour: true, fold: {}, order: {}, hue: { stand: { 'FCTS 2': 0, 'FCTS 10': 1, '': 2 } } }]);
  store(v => { v.group = { by: 'pressure', colour: 0, fold: { stand: { a: 1, 'FCTS 2': true }, who: 'x', nope: { a: true } }, order: { stand: ['FCTS 10', 5, 'FCTS 10', null], month: 'x' }, hue: { stand: { a: 8, b: -1, c: '2', d: 1.5, e: 'length', 'FCTS 2': 3 }, who: [1] }, names: { stand: { 'FCTS 2': 7, 'FCTS 10': '  Ten ' }, membrane: [] } }; });
  eq('what is not a view’s is let go', [G.run('GRP'), G.run('CMP_GNAME.polcurve')], [{ by: '', colour: true, fold: { stand: { 'FCTS 2': true } }, order: { stand: ['FCTS 10'] }, hue: { stand: { 'FCTS 2': 3 } } }, { stand: { 'FCTS 10': 'Ten' } }]);
  [null, 'x', [], 5].forEach(g => store(v => { v.group = g; }));
  eq('…a whole that is no view’s, as one with none', G.el('cmpGroupBy').value, '');
}

// The custom plot: a quantity's curves of three samples against current density, a fourth sample's not on it.
async function custom(page) {
  const G = load(page, { me: ALEX }); G.put(FC);
  G.run(`cmpSetType(CP_TYPE); cpSetX('j'); cpSetSide('j', 'vcell', 'L'); cpSetSide('j', 'pwr', 'R');
    ID_ = (k, q, st) => cpId('K-S1-' + k, q, 's:' + st);
    cpAddCurves('j', [ID_('A', 'vcell', 'b5'), ID_('A', 'pwr', 'b5'), ID_('B', 'vcell', 'b5'), ID_('B', 'vcell', 'c5'), ID_('C', 'vcell', 'c5'), ID_('D', 'vcell', 'c5')])`);
  const rows = () => G.all('#cmpCurves .cmp-group').map(g => [plain(g.querySelector('.cmp-gh')), g.querySelectorAll('.cmp-strow').map(r => plain(r.querySelector('.cmp-scol1')))]);
  eq('the custom plot, ungrouped: a block a sample', [G.all('#cmpCurves .cmp-group').length, G.all('#cmpCurves .cmp-grp').length, G.all('#cmpChart [data-c]').length, options(G)[5]], [0, 4, 0, ['Curve', ['Step (2)', 'Conditions (3)']]]);
  by(G, 'membrane');
  eq('grouped by membrane, a row a curve under each sample', rows(), [['BM-12 1 sample · 1 curve ● ×', ['Cell voltage c5']], ['BM-15R 2 samples · 4 curves ● ×', ['Cell voltage b5', 'Power density b5', 'Cell voltage b5', 'Cell voltage c5']], ['Not recorded 1 sample · 1 curve ● ×', ['Cell voltage c5']]]);
  const drawn = () => G.all('#cmpChart .ln').map(l => [JSON.parse(l.dataset.c)[0].slice(5) + JSON.parse(l.dataset.c)[2].slice(2), l.getAttribute('stroke')]), SH = G.run('GRP_SHADES').dark;
  eq('its curves in their groups’ colours, their markers too', [drawn(), G.all('#cmpChart .cp-mk').map(m => m.getAttribute('stroke'))], [[['Ab5', SH[1][0]], ['Ab5', SH[1][0]], ['Bb5', SH[1][1]], ['Bc5', SH[1][1]], ['Cc5', SH[0][0]], ['Dc5', SH[2][0]]], [SH[1][0], SH[1][0], SH[1][1], SH[1][1], SH[0][0], SH[2][0]]]);
  eq('the squares before its samples', squares(G).map(x => x[1]), [[SH[0][0]], [SH[1][0], SH[1][1]], [SH[2][0]]]);
  const chips = k => { const row = G.all('#cmpPick .cmp-prow').find(r => r.dataset.key === 'K-S1-' + k); return row.querySelectorAll('.cp-chip').map(c => [plain(c.querySelector('.q')), plain(c.querySelector('.s')), (c.querySelector('line') || { getAttribute: () => '' }).getAttribute('stroke'), c.classList.contains('on')]); };
  eq('a chip has its curve’s colour, or its sample’s where it is not on the plot yet', chips('B').filter(c => c[0] === 'Cell voltage'), [['Cell voltage', 'b5', SH[1][1], true], ['Cell voltage', 'c5', SH[1][1], true]]);
  eq('…the sample’s other quantity', chips('A').filter(c => c[1] === 'c5').map(c => c.slice(2)), [[SH[1][0], false], [SH[1][0], false]]);
  G.doc.fire('mouseover', head(G, 0));
  eq('pointing lights a group’s lines and markers', [G.all('#cmpChart .lit').length, G.el('cmpChart').querySelector('svg').classList.contains('pointed')], [2, true]);
  G.doc.fire('mouseover', G.doc.body);
  by(G, 'step');
  eq('by step: a sample’s name before its quantity', rows(), [['b5 80 °C · 100 % RH 3 curves ● ×', ['S1-A Cell voltage', 'S1-A Power density', 'S1-B Cell voltage']], ['c5 conditions differ 3 curves ● ×', ['S1-B Cell voltage 80 °C · 50 % RH', 'S1-C Cell voltage 80 °C · 50 % RH', 'S1-D Cell voltage 80 °C · 55 % RH']]]);
  eq('a chip not on the plot has no colour yet: its group is its step’s', chips('A').filter(c => c[1] === 'c5').map(c => c[2]), ['#8a97a8', '#8a97a8']);
  G.run('grpSetColour()');
  eq('…with the switch off it is its sample’s, as the curve would be drawn', chips('A').filter(c => c[1] === 'c5').map(c => c[2]), ['#47b5ff', '#47b5ff']);
  G.run('grpSetColour()');
  eq('what the colours say here', plain(G.el('cmpTypes').querySelector('.cmp-hint')).slice(0, 72), 'Colour is the group, its shade the sample; the marker is the quantity, f');
  G.run(`CP_SAVED = 'Saved.'; cmpRender()`); const kept = [G.run('CP_SAVED')]; by(G, 'step'); kept.push(G.run('CP_SAVED'));
  eq('what it said of its last export goes once it is grouped otherwise', kept, ['Saved.', '']);
  press(G, head(G, 1).querySelector('[data-help="cmp.group.toggle"]'));
  eq('● hides them', [drawn().map(d => d[0]), plain(head(G, 1).querySelector('[data-help="cmp.group.toggle"]'))], [['Ab5', 'Ab5', 'Bb5'], '○']);
  press(G, head(G, 1).querySelector('[data-help="cmp.group.toggle"]'));
  press(G, head(G, 1).querySelector('[data-help="cmp.group.x"]'));
  eq('× by step takes those curves alone', G.run('CP.curves.j.map(id => cpParse(id)[0].slice(5) + cpParse(id)[1] + cpParse(id)[2])'), ['Avcells:b5', 'Apwrs:b5', 'Bvcells:b5']);
  by(G, 'membrane'); G.run(`cpSetSide('j', 'pwr', 'R')`);
  press(G, head(G, 0).querySelector('[data-help="cmp.group.x"]'));
  eq('× by sample takes its curves off the axes too', G.run('CP.curves.j'), []);
  // the image and the workbook
  G.run(`cpSetSide('j', 'pwr', 'R'); cpAddCurves('j', [ID_('A', 'vcell', 'b5'), ID_('C', 'vcell', 'c5'), ID_('B', 'vcell', 'b5'), ID_('B', 'vcell', 'c5')]); grpSetName('BM-15R', 'New'); cpToggleHidden(ID_('B', 'vcell', 'c5'))`);
  let image = null, book = null;
  G.ctx.fetch = (url, o) => { if (o && /custom-export/.test(url)) book = JSON.parse(o.body); return new Promise(() => {}); };
  G.ctx.image_ = spec => { image = spec; };
  // the legend grouped otherwise while the image is being saved
  G.run(`cmpDownloadPng = (name, spec) => { image_(spec); grpSetBy('stand'); return { then: f => f(true) }; }; cpExport()`); await tick(); by(G, 'membrane');
  eq('its image: under the headings, in their order, the curves counted without them', [image.rows.map(r => (r.head ? '# ' + r.name + ' ' + r.note : r.name + ' ' + r.note.split(' · ')[1].split(' — ')[0])), image.bits.slice(0, 2)], [['# BM-12 1 sample', 'S1-C c5', '# New 2 samples', 'S1-A b5', 'S1-B b5'], ['3 curves', 'grouped by membrane']]);
  eq('its workbook: each curve’s heading as it was at the press, in the legend’s order', book && book.curves.map(c => [c.name, c.series, c.group]), [['S1-C', 'c5', { by: 'Membrane', place: 0, name: 'BM-12', stored: 'BM-12', hue: 0 }], ['S1-A', 'b5', { by: 'Membrane', place: 1, name: 'New', stored: 'BM-15R', hue: 1 }], ['S1-B', 'b5', { by: 'Membrane', place: 1, name: 'New', stored: 'BM-15R', hue: 1 }]]);
  // a view of it
  G.run('CP_EXPORTING = false'); G.ctx.answer = 'Plot'; G.run('cmpSaveView()');
  G.run(`grpSetBy(''); grpSetName('x', 'y'); cmpLoadView('Plot')`);
  eq('its saved view keeps the groups', [G.el('cmpGroupBy').value, heads(G)], ['membrane', ['BM-12 1 sample · 1 curve ● ×', 'New ↺ BM-15R 2 samples · 3 curves ● ×']]);
  // nine samples at b5, the first and the ninth at c5 too: the ninth's colour moved on, its chips not yet on the plot with it
  G.put(MANY.slice(0, 9).map((r, i) => ({ ...r, Data: [unit('polcurve', 'b5', WET), i % 8 ? null : unit('polcurve', 'c5', DRY)].filter(Boolean) })), 'custom');
  G.run(`CP = cpFresh(); GRP = { ...GRP, by: 'step', colour: false }; cpSetX('j'); cpSetSide('j', 'vcell', 'L'); cpSetSide('j', 'pwr', 'R'); cpAddCurves('j', _viewRuns.flatMap(r => cpSeriesOf(r, cpQ('j', 'vcell')).list.map(s => cpId(runKey(r), 'vcell', s.sid))))`);
  const ninth = G.all('#cmpPick .cmp-prow').find(r => r.dataset.key === 'K-M08').querySelectorAll('.cp-chip').map(c => [plain(c.querySelector('.q')), c.classList.contains('on'), c.querySelector('line').getAttribute('stroke')]);
  eq('a chip not on the plot has its sample’s colour as dealt', ninth, [['Cell voltage', true, DARK[1]], ['Cell voltage', true, DARK[1]], ['Power density', false, DARK[1]], ['Power density', false, DARK[1]]]);
  G.run('GRP = { ...GRP, colour: true }');
  // tests' series: a characterization's step and conditions, a hold's conditions, a whole test's none
  const at = (r, plot, axes) => { G.ctx.at_ = [r.bin_id, plot, { plot, axes: axes.map(([title, ylabel, names]) => ({ title, xlabel: 'x', ylabel, lines: names.map((label, i) => ({ label, x: [0, 1], y: [1, 2 + i] })) })) }];
    G.run('((k, plot, sr) => { CMP_SERIES.set(cpListKey(k, plot), sr); CMP_SERIES.set(cpDataKey(k, { plot }), sr); })(...at_)'); };
  G.put([T1, T2, S.a], 'custom'); G.run(`CP = cpFresh(); GRP = { ...GRP, by: '', order: {} }; cpSetX('time')`);
  eq('against hold time, its curves are tests’ series, with no step', options(G)[5], ['Curve', ['Conditions']]);
  [T1, T2].forEach(r => { at(r, 'fcdur_polcurve_evolution', [['80 °C, 100% RH', 'Voltage (V)', ['BOL (b5)', 'EOT (z5)']], ['80 °C, 50% RH', 'Voltage (V)', ['BOL (c5)']]]);
    at(r, 'fcdur_ocv_vs_time', [['', 'Hold OCV (V)', ['95% RH', '30% RH']], ['', 'OCV decay (µV/h)\n20 h windows', ['']]]); });
  const every = () => G.run('cmpRender(); const fam_ = cpX().fam; cpAddCurves(fam_, _viewRuns.flatMap(r => CP_Q[fam_].filter(q => (CP.assign[fam_] || {})[q.id]).flatMap(q => cpSeriesOf(r, q).list.map(s => cpId(runKey(r), q.id, s.sid)))))'.replace('const fam_', 'var fam_'));
  G.run(`cpSetSide('dur', 'ocv', 'L'); cpSetSide('dur', 'dec', 'R')`); every(); by(G, 'cond');
  eq('…a hold under its conditions, what is of a whole test under Not recorded, saying what it is', rows(), [['30% RH 2 curves ● ×', ['T-1 Hold OCV', 'T-2 Hold OCV']], ['95% RH 2 curves ● ×', ['T-1 Hold OCV', 'T-2 Hold OCV']],
    ['Not recorded 2 curves ● ×', ['T-1 OCV decay rate 20 h windows', 'T-2 OCV decay rate 20 h windows']]]);
  G.run(`cpSetX('j'); cpSetSide('j', 'vcell', 'L')`); every(); by(G, 'step');
  eq('against current density, a test’s characterization under its step, beside a sample’s own', rows().map(([h, r]) => [h.replace(/ \d+ curve.*/, ''), r]),
    [['b5 conditions differ', ['T-1 Cell voltage BOL (b5) · 80 °C, 100% RH', 'T-2 Cell voltage BOL (b5) · 80 °C, 100% RH', 'S1-A Cell voltage 80 °C · 100 % RH']], ['c5 conditions differ', ['T-1 Cell voltage BOL (c5) · 80 °C, 50% RH', 'T-2 Cell voltage BOL (c5) · 80 °C, 50% RH', 'S1-A Cell voltage 80 °C · 50 % RH']], ['z5 80 °C, 100% RH', ['T-1 Cell voltage EOT (z5)', 'T-2 Cell voltage EOT (z5)']]]);
}

// ── small breaks of the page, each of which the checks must catch: [what, the words, theirs in its place] ──
const BREAKS = [
  ['a stand’s ends kept', "if (field === 'stand') return String(run.stand || '').trim();", "if (field === 'stand') return String(run.stand || '');"],
  ['the first who analysed it', 'return lkBy(run).slice(-1)[0] ||', 'return lkBy(run)[0] ||'],
  ['claims forgotten', "|| (lkClaims(run)[0] || {}).e || '';", "|| '';"],
  ['a month from the analysis date', "String(run.run_date || '').slice(0, 7)", "String(run.run_date || run.timestamp || '').slice(0, 7)"],
  ['a day for a month', "String(run.run_date || '').slice(0, 7)", "String(run.run_date || '').slice(0, 10)"],
  ['the exact loading', '  return bfListed(run, field);\n}\n// How a value reads. A person', '  return bfValue(run, field);\n}\n// How a value reads. A person'],
  ['you for your name', "grpAt(_viewPeople, v) || (LK_ME", "(LK_ME && LK_ME.email === v && 'You') || grpAt(_viewPeople, v) || (LK_ME"],
  ['the wrong month', 'GRP_MONTHS[Number(v.slice(5)) - 1]', 'GRP_MONTHS[Number(v.slice(5))]'],
  ['numbers as letters', "text(a).localeCompare(text(b), undefined, { numeric: true })", 'text(a).localeCompare(text(b))'],
  ['people by address', "field === 'who' ? v => grpText(field, v) : undefined", 'undefined'],
  ['as they come', "const az = bfOrder(values, field === 'who' ? v => grpText(field, v) : undefined)", 'const az = values.slice()'],
  ['no cell among the cells', 'if (none >= 0) az.push(...az.splice(none, 1));', ''],
  ['the order dragged forgotten', 'const kept = (GRP.order[field] || []).filter', 'const kept = [].filter'],
  ['a new group after Not recorded', "last = kept[kept.length - 1] === '' ? kept.splice(-1) : [];", 'last = [];'],
  ['a whole test’s step', "k === 'step' ? !test", "k === 'step' ? true"],
  ['a whole test’s conditions', "k === 'cond' ? custom || !cmpWholeType(CMP_TYPE)", "k === 'cond' ? true"],
  ['who with no sign-in', "k === 'who' ? !!LK_ME", "k === 'who' ? true"],
  ['a test’s series’ step on the custom plot', "test = custom ? cpX().fam === 'dur' :", 'test = custom ? false :'],
  ['a field the type has not', 'const grpBy = () => (grpFields().some(([, keys]) => keys.includes(GRP.by)) ? GRP.by : \'\');', 'const grpBy = () => GRP.by;'],
  ['a cell called a step', "return 'Cell';", "return 'Step';"],
  ['no counts', "${items.length ? ` (${new Set(items.map(it => grpValue(it, k))).size})` : ''}", ''],
  ['curves counted for groups', 'new Set(items.map(it => grpValue(it, k))).size', 'items.map(it => grpValue(it, k)).length'],
  ['the hint for samples alone', "by ? 'Click a sample or group name to rename it.' : ", ''],
  ['one shade a group', 'shades[g.hue][dealt.get(k)]', 'shades[g.hue][0]'],
  ['five shades of nine', 'GRP.colour ? shades[0].length : CMP_PAL.length', 'GRP.colour ? 5 : CMP_PAL.length'],
  ['a shade by its place under each step', 'shades[g.hue][dealt.get(k)]', 'shades[g.hue][g.keys.indexOf(k) % 9]'],
  ['the colours past their number', 'all.reduce((a, c) => (uses(c) < uses(a) ? c : a))', '7'],
  ['two of few groups one colour', '(!uses(c) || shared-- > 0)', 'true'],
  ['all that share one parted at once', '(!uses(c) || shared-- > 0)', '!uses(c)'],
  ['a colour by its place in the list', "hue = hues.get(v), name = grpAt(names, v);", "hue = values.indexOf(v) % 8, name = grpAt(names, v);"],
  ['a colour taken from one gone', 'const fresh = all.find(c => !uses(c) && !gone.some(([, x]) => x === c));', 'const fresh = all.find(c => !uses(c));'],
  ['one gone forgotten', '[...gone.filter(([, c]) => !uses(c)), ...hue]', '[...hue]'],
  ['one back in a colour in use', '[...gone.filter(([, c]) => !uses(c)), ...hue]', '[...gone, ...hue]'],
  ['a colour for every field', 'const all = GRP_SHADES.dark.map((_, c) => c), had = GRP.hue[field] || {}', 'const all = GRP_SHADES.dark.map((_, c) => c), had = Object.assign({}, ...Object.values(GRP.hue))'],
  ['the dark shades on the light surface', "GRP_SHADES[grpLight() ? 'light' : 'dark']", 'GRP_SHADES.dark'],
  ['the light shades on the dark one', 'parseInt(m[1], 16) > 127', 'parseInt(m[1], 16) > 1'],
  ['two of a group in one colour', 'j < n && uses(best); j++', 'false; j++'],
  ['a crowded step before a small one', 'g.keys.length > n ? 1 : 1000', '1'],
  ['dealt once', '[1, 2].forEach(() => samples.forEach(k => {', '[1].forEach(() => samples.forEach(k => {'],
  ['colours from the palette’s first', 'k => (GRP.colour ? 0 : order.indexOf(k))', '() => 0'],
  ['shades from its place on the chart', 'k => (GRP.colour ? 0 : order.indexOf(k))', 'k => order.indexOf(k)'],
  ['the switch does nothing', 'g.tint.set(k, GRP.colour ? shades', 'g.tint.set(k, true ? shades'],
  ['the chart in the samples’ own colours', "(GRP_NOW && GRP_NOW.paint.get(cmpCurveId(k, step)))\n  || CMP_PAL", 'CMP_PAL'],
  ['a second row of one colour', 'g.items.forEach(it => paint.set(it.id, g.tint.get(it.key)));', 'g.items.slice(0, 1).forEach(it => paint.set(it.id, g.tint.get(it.key)));'],
  ['the heading coloured with the switch off', 'const tints = GRP.colour ? [g.shade] : g.folded ? [...new Set(g.tint.values())] : [];', 'const tints = g.folded && !GRP.colour ? [...new Set(g.tint.values())] : [g.shade];'],
  ['no squares on a folded one', 'g.folded ? [...new Set(g.tint.values())] : []', '[]'],
  ['many squares as wide as one', "tints.length > 3 ? ' many' : ''", "''"],
  ['the handle as with no groups', "const grpHandle = i => (i == null ?", 'const grpHandle = i => (true ?'],
  ['a folded group’s rows left', "${g.folded ? '' : body}", '${body}'],
  ['a fold for every field', 'fold = GRP.fold[field],', 'fold = Object.assign({}, ...Object.values(GRP.fold)),'],
  ['Fold all folds always', "grpSetFold(GRP_NOW.groups.map(g => g.v), !GRP_NOW.groups.every(g => g.folded));", 'grpSetFold(GRP_NOW.groups.map(g => g.v), true);'],
  ['Open all said too soon', "groups.length && groups.every(g => g.folded) ? 'Open all'", "groups.some(g => g.folded) ? 'Open all'"],
  ['the keyboard lost', 'if (to) to.focus({ preventScroll: true });', ''],
  ['the page scrolled to it', 'if (to) to.focus({ preventScroll: true });', 'if (to) to.focus();'],
  ['hidden when one is', 'const grpOff = g => g.items.every(', 'const grpOff = g => g.items.some('],
  ['● turns each over', 'if (show) CMP_HIDDEN.delete(it.id); else CMP_HIDDEN.add(it.id); });', 'if (CMP_HIDDEN.has(it.id)) CMP_HIDDEN.delete(it.id); else CMP_HIDDEN.add(it.id); });'],
  ['× by step takes the samples', '  if (!own) g.keys.forEach(k => CMP_SEL.delete(k));', '  if (true) g.keys.forEach(k => CMP_SEL.delete(k));'],
  ['a sample with no steps kept', 'if (!steps.size) CMP_SEL.delete(it.key); }\n  });', '}\n  });'],
  ['× leaves curves off the axes', '(CP.curves[fam] || []).filter(id => keys.has((cpParse(id) || [])[0]))', 'g.items.map(it => it.id)'],
  ['a custom group not hidden', 'if (show) delete hidden[it.id]; else hidden[it.id] = true;', ''],
  ['a name for every field', "const grpNames = field => (CMP_GNAME[CMP_TYPE] || {})[field] || {};", 'const grpNames = field => Object.assign({}, ...Object.values(CMP_GNAME[CMP_TYPE] || {}));'],
  ['a name for every type', "const grpNames = field => (CMP_GNAME[CMP_TYPE] || {})[field] || {};", "const grpNames = field => (Object.values(CMP_GNAME)[0] || {})[field] || {};"],
  ['a name untrimmed', "const field = grpBy(), typed = String(name == null ? '' : name).trim(), mine", "const field = grpBy(), typed = String(name == null ? '' : name), mine"],
  ['the stored name kept as a name', '!typed || typed === grpText(field, v) ? mine', '!typed ? mine'],
  ['an empty name kept', '!typed || typed === grpText(field, v) ? mine', 'typed === grpText(field, v) ? mine'],
  ['"__proto__" not named', 'const grpWith = (o, v, x) => Object.fromEntries([...Object.entries(o || {}).filter(([k]) => k !== v), [v, x]]);', 'const grpWith = (o, v, x) => { const n = { ...o }; n[v] = x; return n; };'],
  ['"__proto__" not folded', 'Object.fromEntries([...left, ...(on ? values.map(v => [v, true]) : [])])', '(() => { const n = {}; left.forEach(([v]) => { n[v] = true; }); if (on) values.forEach(v => { n[v] = true; }); return n; })()'],
  ['a name as markup', 'onclick="grpRename(${i})"${was}>${escapeHtml(g.name)}</button>', 'onclick="grpRename(${i})"${was}>${g.name}</button>'],
  ['Escape keeps', "if (ev.key === 'Escape') { GRP_EDIT = null;", "if (ev.key === 'Escape') { grpNameKeep(); return;"],
  ['Enter leaves the keyboard nowhere', "CMP_NAME_REFOCUS = { g: GRP_EDIT, by: ev.key === 'Tab' ? (ev.shiftKey ? -1 : 1) : 0 };", ''],
  ['Tab goes back', 'ev.shiftKey ? -1 : 1) : 0 };\n  if (ev.key === \'Escape\') { GRP_EDIT', 'ev.shiftKey ? 1 : -1) : 0 };\n  if (ev.key === \'Escape\') { GRP_EDIT'],
  ['the stored name not beside it', "const sub = typing ? '' : [g.named ? g.text : '', g.cond]", "const sub = typing ? '' : ['', g.cond]"],
  ['a field left open on another type', 'CMP_NAME_EDIT = null; GRP_EDIT = null;', 'CMP_NAME_EDIT = null;'],
  ['dragged while typed in', "draggable=\"${typing ? 'false' : 'true'}\" ondragstart=\"grpDragStart", 'draggable="true" ondragstart="grpDragStart'],
  ['a sample’s field on every row', 'if (CMP_NAME_EDIT === k && (!at || CMP_NAME_AT === at)) {', 'if (CMP_NAME_EDIT === k) {'],
  ['…the keyboard on its first row', '&& (!back.at || b.dataset.at === back.at)', ''],
  ['conditions said though they differ', "conds.length > 1 ? 'conditions differ' : conds[0] || ''", "conds[0] || ''"],
  ['…and not in each row', "cmpActNote(k, u.step, sr) || (at.mixed ? u.cond || '—' : '')", "cmpActNote(k, u.step, sr) || ''"],
  ['no step in a row by conditions', "GRP_NOW.field === 'cond' ? `\n             <span class=\"st\">", "false ? `\n             <span class=\"st\">"],
  ['a cell’s conditions twice', "[at && GRP_NOW.field === 'cond' ? '' : u.cond, cmpElxNote(sr)]", '[u.cond, cmpElxNote(sr)]'],
  ['a sample dragged to another group', ' || ev.currentTarget.dataset.g !== CMP_DRAG_G) return;', ') return;'],
  ['a group dropped on the wrong side', 'order.splice(order.indexOf(at) + (above ? 0 : 1), 0, src);', 'order.splice(order.indexOf(at) + (above ? 1 : 0), 0, src);'],
  ['the places of those not here lost', "...runs.map(run => grpValue({ run }, field)), ...(GRP.order[field] || [])]);", ']);'],
  ['…of those of other samples', "...runs.map(run => grpValue({ run }, field)), ", ''],
  ['a saved word on the last export kept', 'function grpChanged() { if (CMP_TYPE === CP_TYPE) cpChanged(); cmpRender(); }', 'function grpChanged() { cmpRender(); }'],
  ['the custom plot’s words silent on groups', "? grpHint() + '; the marker is the quantity", "? 'Colour is the sample; the marker is the quantity"],
  ['a name field left on another field', 'GRP = { ...GRP, by: field }; GRP_EDIT = null; grpChanged(); }', 'GRP = { ...GRP, by: field }; grpChanged(); }'],
  ['a row silent on why it is not drawn', "nodata ? 'no plot data' : cmpActNote(k, u.step, sr) || (at.mixed", "(at.mixed"],
  ['a row’s line that does not break', '.cmp-gline { display: flex; flex-wrap: wrap;', '.cmp-gline { display: flex;'],
  ['a chip in the sample’s own colour', "GRP_NOW.tone(k) || grpTint(k) || own)", 'grpTint(k) || own)'],
  ['a group dragged onto itself', 'if (GRP_DRAG === null || GRP_NOW.groups[i].v === GRP_DRAG) return;', 'if (GRP_DRAG === null) return;'],
  ['a drag begun with none', 'if (GRP_DRAG === null || GRP_NOW.groups[i].v === GRP_DRAG) return;', 'if (GRP_NOW.groups[i].v === GRP_DRAG) return;'],
  ['the mark left as it goes off', "if (!ev.currentTarget.contains(ev.relatedTarget)) ev.currentTarget.classList.remove('drop-above', 'drop-below');\n}\nfunction grpDragDrop", "}\nfunction grpDragDrop"],
  ['the mark left behind', "e.classList.remove('dragging', 'drop-above', 'drop-below'));\n}\n\n// ── what is pointed at", "e.classList.remove('dragging'));\n}\n\n// ── what is pointed at"],
  ['pointing at a heading lights nothing', "hot === 'g' + g.v ? g.items", "hot === 'x' + g.v ? g.items"],
  ['a sample lights its group', "g.items.filter(it => it.key === hot.slice(1))", "(g.items.some(it => it.key === hot.slice(1)) ? g.items : [])"],
  ['all fades for a hidden group', "svg.classList.toggle('pointed', on.length > 0);", "svg.classList.toggle('pointed', ids.size > 0);"],
  ['lit for good', "svg.querySelectorAll('.lit').forEach(e => e.classList.remove('lit'));", ''],
  ['pointing lost as it is drawn again', "  grpPoint(GRP_HOT);\n  cmpWireChart();\n  cmpObserveSize();\n  cmpRenderPick();", "  cmpWireChart();\n  cmpObserveSize();\n  cmpRenderPick();"],
  ['a press as the keyboard', "ev.target.matches && ev.target.matches(':focus-visible')", 'ev.target.matches'],
  ['a pointer gone still pointing', "() => { if (GRP_HOT) grpPoint(''); }", '() => {}'],
  ['the curves not told apart', "of = GRP_NOW ? { of: cmpCurveId(u.key, u.step) } : {};", 'of = {};'],
  ['said ungrouped too', "of = GRP_NOW ? { of: cmpCurveId(u.key, u.step) } : {};", 'of = { of: cmpCurveId(u.key, u.step) };'],
  ['a band of no curve', '<path class="band hl"${of(s)} d="${up}', '<path class="band hl" d="${up}'],
  ['markers of no curve', '<path class="cp-mk"${of(c)} d=', '<path class="cp-mk" d='],
  ['a hidden group’s heading exported', 'return !mine.length ? [] : [{ head: true', 'return [{ head: true'],
  ['a folded group not exported', 'const mine = g.items.filter(it => by.has(it.id));\n    return !mine', 'const mine = g.folded ? [] : g.items.filter(it => by.has(it.id));\n    return !mine'],
  ['every sample of a group counted', 'note: grpCount(mine)[0] }', 'note: grpCount(g.items.concat({ key: 0 }))[0] }'],
  ['a heading on the image not drawn', '        clone.appendChild(nm);\n        clone.appendChild(mk(\'line\', { x1: 16, y1: y + 6', '        clone.appendChild(mk(\'line\', { x1: 16, y1: y + 6'],
  ['no room for the headings', '(r.head ? GROUP : ROW), 0) + 18', 'ROW, 0) + 18'],
  ['the headings counted as curves', 'const n = rows.filter(r => !r.head).length;', 'const n = rows.length;'],
  ['the image faded', "  if (GRP_HOT) grpPoint('');          // nothing of the chart faded for what is pointed at\n", ''],
  ['a long name over the image’s edge', "cmpFitText(r.name, 12, 600, w - (r.color ? 34 : 16) - 14 - 90)", 'r.name'],
  ['the stored name exported', "[{ head: true, name: g.name,", "[{ head: true, name: g.text,"],
  ['a colour exported with the switch off', "color: GRP.colour ? g.shade : '',", 'color: g.shade,'],
  ['the server told no stored name', 'name: g.name, stored: g.text, ...(GRP.colour', 'name: g.name, stored: g.name, ...(GRP.colour'],
  ['the server not told which heading', 'place: at, name: g.name', 'name: g.name'],
  ['the server told a colour with the switch off', '...(GRP.colour ? { hue: g.hue } : {})', 'hue: g.hue'],
  ['curves sent as they were added', "grpSorted(cmpSelected(), u => cmpCurveId(u.key, u.step)).forEach(u => {", 'cmpSelected().forEach(u => {'],
  ['curves sent with no heading', "...grpSent(cmpCurveId(u.key, u.step)) }));", '}));'],
  ['a custom curve sent with no heading', '    ...grpSent(c.id),\n', ''],
  ['the custom workbook’s headings read after the image', 'const curves = drawn.map(c => ({', 'const curves = { toJSON: () => drawn.map(c => ({', "    pick: c.pick }));\n", "    pick: c.pick })) };\n"],
  ['a whole test’s series a condition', "(c.sid.startsWith('s:') || (c.q.dur && c.q.dur.one) ? '' : c.label)", "(c.sid.startsWith('s:') ? '' : c.label)"],
  ['a characterization’s step not read', "c.sid.slice(2) : cpStepOf(c),", "c.sid.slice(2) : '',"],
  ['its conditions not said', "at.mixed ? c.sub : ''].filter(Boolean)", "''].filter(Boolean)"],
  ['the custom image in the samples’ order', 'const all = grpSorted(cpPainted(X, A).filter(c => !CP.hidden[c.id]).sort(cpByRow), c => c.id);', 'const all = cpPainted(X, A).filter(c => !CP.hidden[c.id]).sort(cpByRow);'],
  ['a custom plot in its samples’ colours', 'if (GRP_NOW) all.forEach(c => { c.color = GRP_NOW.paint.get(c.id); });', ''],
  ['chips in their samples’ own colours', "const color = grpChip(id, k, colours.get(k)) || '#8a97a8';", "const color = colours.get(k) || '#8a97a8';"],
  ['a chip in a colour not known', "(GRP_NOW.own && GRP.colour ? '' : GRP_NOW.tone(k) || grpTint(k) || own)", '(GRP_NOW.tone(k) || grpTint(k) || own)'],
  ['a custom square in the sample’s own', '${grpTint(k) || colours.get(k)}', '${colours.get(k)}'],
  ['a view with no groups', "    group: grpSaved(),\n    // Statistical", '    // Statistical'],
  ['a custom view with none', 'group: grpSaved(), saved: new Date()', 'saved: new Date()'],
  ['a view’s groups not opened', '  grpOpen(v.group);\n', ''],
  ['an old view grouped as before', "GRP = !s ? { ...GRP, by: '' } :", 'GRP = !s ? GRP :'],
  ['an old view’s switch turned on', "GRP = !s ? { ...GRP, by: '' } :", "GRP = !s ? { ...GRP, by: '', colour: true } :"],
  ['another type’s names dropped', '  CMP_GNAME = { ...CMP_GNAME };\n', '  CMP_GNAME = {};\n'],
  ['a field no page has', "by: known.includes(s.by) ? s.by : '',", 'by: s.by,'],
  ['the switch off for want of a word', 'colour: s.colour !== false,', 'colour: !!s.colour,'],
  ['a view with no colours', 'order: GRP.order, hue: GRP.hue, names', 'order: GRP.order, names'],
  ['anything a colour', 'pairs(o, v => Number.isInteger(v) && v >= 0 && v < GRP_SHADES.dark.length)', 'pairs(o, v => GRP_SHADES.dark[v] !== undefined)'],
  ['the computer’s own switch of theme missed', "window.matchMedia('(prefers-color-scheme: light)').addEventListener('change', _themeChangedRedraw);\n", ''],
  ['anything a fold', 'pairs(o, v => v === true)', 'pairs(o, v => true)'],
  ['anything a name', "pairs(o, v => str(v) && v.trim())", 'pairs(o, v => String(v).trim())'],
  ['a name not trimmed as a view opens', 'got.map(([v, n]) => [v, n.trim()])', 'got'],
  ['a place twice', '[...new Set(a.filter(str))]', 'a.filter(str)'],
  ['a group called constructor renamed', 'const grpAt = (o, v) => (o && Object.prototype.hasOwnProperty.call(o, v) ? o[v] : undefined);', 'const grpAt = (o, v) => (o ? o[v] : undefined);'],
  ['tests counted as samples', "return CMP_TYPE !== CP_TYPE && cmpUnitWord(CMP_TYPE) === 'test' ? [grpMany(n, 'test')]", "return false ? [grpMany(n, 'test')]"],
  ['one curves', "`${n} ${word}${n === 1 ? '' : 's'}`", '`${n} ${word}s`'],
  ['the colours said as ungrouped', "grpBy() && GRP.colour ? 'Colour is the group, its shade the sample'", "false ? 'Colour is the group, its shade the sample'"],
  ['the statistical curve among them', 'innerHTML = statHtml + legend.join(\'\')', 'innerHTML = legend.join(\'\') + statHtml'],
];

(async () => {
  await checks(PAGE);
  breaking = true;
  const was = pass, missed = [];
  for (const [what, ...swaps] of BREAKS) {
    let page = PAGE, caught = false;
    for (let i = 0; i < swaps.length; i += 2) {
      const parts = page.split(swaps[i]);
      if (parts.length !== 2) missed.push(`${what}: its words are on the page ${parts.length - 1} times`);
      page = parts.join(swaps[i + 1]);
    }
    try { await checks(page); } catch (e) { caught = true; }
    if (!caught) missed.push(what);
  }
  breaking = false;
  pass = was + BREAKS.length - missed.length;
  eq('breaks not caught', missed, []);
  console.log(`${pass} passed, ${fail} failed (${BREAKS.length - missed.length} of ${BREAKS.length} breaks caught)`);
  process.exit(fail ? 1 : 0);
})();
