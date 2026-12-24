/* Offline harness for how Comparisons reads its curves (app/templates/index.html, cmpLoadSeries; December 2026): each asked
   for once, however often the chart is drawn again while it is on its way; what a row and the chart say of one on its way,
   one not stored and one the store could not be read for; and when the last is asked for again.
     The page's own script runs whole on its own markup, on a small fake page (page_dom.js); the server's answers, and the
   clock the retries wait by, are given here. Then small breaks of the page that these checks must catch. Every name and
   number is invented.

   Run:  node scripts/helpers/test_page_loading.js */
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

// A break can leave a promise refused with nobody to hear it; the page as it is may not.
process.on('unhandledRejection', e => { if (!breaking) { fail++; console.log('  FAIL a promise refused and not heard: ' + e); } });

// ── invented samples, as the run list has them ──
const run = (name, script, Data) => ({ bin_id: 'K-' + name, sample_name: name, timestamp: '2026-12-10T10:00:00Z', job_id: 'j-' + name, run_date: '2026-12-10', stand: 'FCTS 1', script, Data });
const TEST = (name, h) => run(name, 'FC Durability', [{ Analysis: 'fc_durability', step: '', Conditions: {}, key_values: { 'Hours to death': h, 'Hours tested': 400 } }]);
const [T1, T2, T3] = [TEST('T-1', 71), TEST('T-2', 72), TEST('T-3', 73)];
const POL = (name, steps) => run(name, 'Fuel Cell Full Analysis', steps.map(step => ({ Analysis: 'polcurve', step, Conditions: { T_C: 80, RH_pct: 100 }, key_values: { OCV: 0.94 } })));
const P1 = POL('P-1', ['b5', 'c5']), P2 = POL('P-2', ['b5']);
const MANY = Array.from({ length: 70 }, (_, i) => POL('M-' + String(i).padStart(2, '0'), ['b5']));
const E1 = run('E-1', 'Electrolyzer Pol Curve', ['a1', 'b1'].map(step => ({ Analysis: 'elx_polcurve', step, Conditions: { T_C: 80, P_value: 30, P_unit: 'barg' }, key_values: { 'V @ 1 A/cm²': 1.7 } })));

// ── the page ──
let SOURCE = [null, null, null];
function load(page) {
  if (SOURCE[0] !== page) {
    const body = page.slice(page.indexOf('<body'), page.indexOf('</body>'));
    SOURCE = [page, body.replace(/<script[\s\S]*?<\/script>/g, '').replace(/<!--[\s\S]*?-->/g, '').replace(/^<body[^>]*>/, ''),
              [...page.matchAll(/<script(?![^>]*\bsrc=)([^>]*)>([\s\S]*?)<\/script>/g)].filter(m => !/json/.test(m[1])).map(m => new vm.Script(m[2]))];
  }
  const doc = { activeElement: null, scrolled: [], on: {} };
  doc.root = new El(doc, 'html'); doc.documentElement = doc.root; doc.body = new El(doc, 'body'); doc.head = new El(doc, 'head'); doc.root.appendChild(doc.body);
  doc.body.innerHTML = SOURCE[1];
  Object.assign(doc, { createElement: t => new El(doc, t), createElementNS: (n, t) => new El(doc, t), getElementById: id => doc.root.querySelector('#' + id),
    querySelector: s => doc.root.querySelector(s), querySelectorAll: s => doc.root.querySelectorAll(s), removeEventListener() {},
    addEventListener: (t, f) => { (doc.on[t] = doc.on[t] || []).push(f); }, fire() {} });
  const media = { matches: false, addEventListener() {} }, idle = class { observe() {} disconnect() {} }, kept = {};
  const win = { addEventListener() {}, removeEventListener() {}, innerWidth: 1440, innerHeight: 900, scrollX: 0, scrollY: 0, matchMedia: () => media, location: { hash: '', search: '', href: 'http://portal/' }, document: doc };
  // What the page asked for its curves, each to be answered below; and the waits it set, passed by hand.
  const G = { doc, asks: [], waits: [], timers: 0, said: [], logged: [] };
  const post = (url, o) => (url === '/api/view/compare' ? (G.compared = JSON.parse(o.body), new Promise(() => {}))
    : url !== '/api/view/series' ? new Promise(() => {}) : new Promise((yes, no) => {
    const sels = JSON.parse(o.body).selections;
    const send = (status, body) => yes({ ok: status === 200, status, headers: { get: () => null }, json: () => (body === undefined ? Promise.reject(new SyntaxError('not JSON')) : Promise.resolve(body)) });
    if (o.signal) o.signal.addEventListener('abort', () => no(o.signal.reason));
    G.asks.push({ sels, who: sels.map(s => `${s.key.slice(2)}${s.step ? ' ' + s.step : ''}`), send, lost: () => no(new TypeError('Failed to fetch')),
      // each answered as `how` says: 'stored', 'none', 'silent' (left out), or else why it could not be read
      answer: (how = () => 'stored') => { const d = { series: [], missing: [] };
        sels.forEach(s => { const h = how(s); if (h === 'stored') d.series.push(curve(s)); else if (h.y) { const v = curve(s); v.axes[0].lines[0].y = h.y; d.series.push(v); } else if (h !== 'silent') d.missing.push({ ...s, reason: h === 'none' ? 'no stored plot data' : h }); });
        send(200, d); } });
  }));
  const ctx = { document: doc, window: win, console: { ...console, error: (...a) => G.logged.push(a.map(String).join(' ')) }, location: win.location, navigator: { userAgent: '' }, Intl, URL, URLSearchParams, AbortController, performance: { now: () => 0 },
    localStorage: { getItem: k => (k in kept ? kept[k] : null), setItem: (k, v) => { kept[k] = String(v); }, removeItem: k => { delete kept[k]; } },
    sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} }, fetch: post, setTimeout: (f, ms) => { G.waits.push([ms, f, ++G.timers]); return G.timers; }, clearTimeout: id => { G.waits = G.waits.filter(w => w[2] !== id); }, setInterval: () => 0, clearInterval() {}, requestAnimationFrame: () => 0,
    getComputedStyle: () => ({ getPropertyValue: () => '' }), ResizeObserver: idle, MutationObserver: idle, IntersectionObserver: idle, Blob: class {}, FormData: class {}, alert: m => G.said.push(m), confirm: () => true, prompt: () => null };
  win.fetch = post;
  vm.createContext(ctx);
  SOURCE[2].forEach(s => s.runInContext(ctx));
  G.run = code => vm.runInContext(code, ctx);
  G.el = id => doc.getElementById(id);
  G.all = s => doc.root.querySelectorAll(s);
  G.waits.length = 0; G.asks.length = 0; G.logged.length = 0;
  G.open = (type, runs) => { ctx.runs_ = runs; ctx.type_ = type; G.run("_viewRuns = runs_; _viewLoaded = true; _viewFams = new Set(['fc', 'elx']); _vfBothFamilies = true; VF_FAMILY = ''; CMP_SEL = new Map(); CMP_HIDDEN = new Set(); CMP_STATS = []; cmpSetType(type_)"); };
  G.add = (r, step) => G.run(`cmpToggleAdd('${r.bin_id}', ${step ? `'${step}'` : 'CMP_WHOLE'})`);
  G.take = r => G.run(`cmpDropSample('${r.bin_id}')`);
  G.draw = () => G.run('cmpRender()');
  // The waits of this long that are up: run, and forgotten.
  G.wait = async ms => { const due = G.waits.filter(w => w[0] === ms); G.waits = G.waits.filter(w => w[0] !== ms); due.forEach(w => w[1]()); await tick(); return due.length; };
  G.retries = () => G.waits.map(w => w[0]).filter(ms => ms >= 1000);
  G.rows = () => G.all('#cmpCurves .cmp-strow').map(r => [r.querySelector('.cond').textContent, r.classList.contains('off') ? 'dim' : '', r.getAttribute('title') || '']);
  G.words = () => G.rows().map(r => r[0]);
  G.chart = () => (G.el('cmpChart').querySelector('.cmp-empty') ? G.el('cmpChart').querySelector('.cmp-empty').textContent : 'drawn');
  G.lines = () => G.all('#cmpChart .ln').length;
  G.note = () => { const w = G.el('cmpNote').querySelector('.warn'); return w ? w.textContent.trim() : ''; };
  G.asked = () => { const a = G.asks.slice(); G.asks.length = 0; return a; };
  // An export: each row of its image as [its name, its words], and what the server is to compare.
  G.image = () => G.run('cmpExportRows()').map(r => [r.name, r.note]);
  G.compare = async () => { G.compared = null; G.run('cmpDownloadPng = async () => true; exportComparison()'); await tick(); return G.compared && G.compared.selections.map(s => [s.plot, s.offset_h]); };
  return G;
}
// A stored plot, as the server answers a request for it.
function curve(s) {
  const pt = s.plot_type || s.analysis, line = label => ({ label, x: [0, 1, 2], y: [0.9, 0.7, 0.6] });
  if (pt === 'fcdur_rh_cycles') return { key: s.key, plot: pt, plot_type: pt, analysis: s.analysis, step: '', sample_name: s.key.slice(2), axes: [{ title: '', xlabel: 'Hold time (h)', ylabel: 'RH cycles', lines: [{ label: 'RH cycles completed', x: [0, 1, 2], y: [0, 10, 20] }] }] };
  if (pt === 'activation') return { key: s.key, plot: `${pt}_${s.step}`, plot_type: pt, analysis: s.analysis, step: s.step, sample_name: s.key.slice(2), axes: [
    { title: '', is_twin: false, xlabel: 'Time (hr)', ylabel: 'Current density (A/cm²)', lines: [{ label: 'j', x: [0, 5, 10], y: [0.1, 0.5, 1] }] },
    { title: '', is_twin: true, xlabel: 'Time (hr)', ylabel: 'Voltage (V)', lines: [{ label: 'V', x: [0, 5, 10], y: [0.6, 0.6, 0.6] }] }] };
  if (pt === 'eis') return { key: s.key, plot: `${pt}_${s.step}`, plot_type: pt, analysis: s.analysis, step: s.step, sample_name: s.key.slice(2), axes: [
    { title: 'Nyquist', xlabel: 'Z′ (Ω·cm²)', ylabel: '−Z″ (Ω·cm²)', lines: [{ label: 'Data', x: [0.05, 0.1, 0.2, 0.3], y: [0, 0.05, 0.08, 0] }] },
    { title: 'Bode', xlabel: 'Frequency (Hz)', ylabel: '|Z|', lines: [{ label: 'Data', x: [10000, 1000, 100, 1], y: [0.05, 0.1, 0.2, 0.3] }] }] };
  const axes = pt === 'fcdur_ocv_vs_time' ? [{ title: '', xlabel: 'Hold time (h)', ylabel: 'Hold OCV (V)', lines: [line('95% RH')] }]
    : pt === 'elx_polcurve' ? [{ title: '', xlabel: 'x', ylabel: 'y', lines: [line('Cycle 1')] }]
    : [{ title: '', xlabel: 'j (A/cm²)', ylabel: 'V', lines: [line('Cell voltage')] }];
  return { key: s.key, plot: `${pt}_${s.step}`, plot_type: pt, analysis: s.analysis, step: s.step, sample_name: s.key.slice(2), axes };
}
const tick = async () => { for (let i = 0; i < 4; i++) await new Promise(done => setImmediate(done)); };
const DOWN = 'RuntimeError: JSONBin call failed after 3 attempts: timed out';
const YET = 'could not be read yet', NOT = 'could not be read';

async function checks(page) {
  let G = load(page), a, b, c;

  // ── each asked for once ──
  G.open('fcdur_ocv', [T1, T2, T3]);
  eq('with nothing on the chart, nothing is asked for', [G.asked().length, G.chart()], [0, 'No curves selected — add one below.']);
  G.add(T1);
  eq('a test added is asked for: its OCV trace, whole', G.asks.map(x => x.sels), [[{ key: 'K-T-1', analysis: 'fc_durability', step: '', plot_type: 'fcdur_ocv_vs_time', full: true }]]);
  G.add(T2); G.add(T3);
  eq('two more added while it is on its way: each asked for alone, none again', G.asks.map(x => x.who), [['T-1'], ['T-2'], ['T-3']]);
  eq('their rows say so, undimmed, and so does the chart', [G.rows(), G.chart()], [Array(3).fill(['loading…', '', '']), 'Loading curves…']);
  G.draw(); G.run("cmpToggleStep('K-T-1', CMP_WHOLE)"); G.run("cmpToggleStep('K-T-1', CMP_WHOLE)");
  eq('the chart drawn again asks for nothing', G.asks.length, 3);
  [a, b, c] = G.asked();
  c.answer(); await tick();
  eq('the last answers first: it is drawn, the others still on their way', [G.words(), G.lines()], [['loading…', 'loading…', 'died at 73 h'], 1]);
  eq('…and are not asked for again', G.asks.length, 0);
  a.answer(); await tick(); b.answer(); await tick();
  eq('then all three', [G.words(), G.lines(), G.asked().length], [['died at 71 h', 'died at 72 h', 'died at 73 h'], 3, 0]);
  G.take(T1); G.add(T1);
  eq('one taken off and put back is drawn from what was read', [G.asked().length, G.lines(), G.retries()], [0, 3, []]);
  G = load(page); G.open('fcdur_ocv', [T1, T2]);
  G.add(T1); G.take(T1); G.add(T1);
  eq('one taken off and put back while it is on its way: not asked for again', G.asks.map(x => x.who), [['T-1']]);

  // ── not stored ──
  G = load(page); G.open('fcdur_ocv', [T1, T2]);
  G.add(T1); G.asked()[0].answer(() => 'none'); await tick();
  eq('not stored: its row says so, dimmed, and it is not asked for again', [G.rows(), G.asked().length, G.retries(), G.note(), G.logged], [[['no plot data', 'dim', 'No plot data stored for this step']], 0, [], '', []]);
  G.take(T1); G.add(T1);
  eq('…nor when it is put back', [G.words(), G.asked().length], [['no plot data'], 0]);
  G.add(T2); G.asked()[0].answer(() => "KeyError: \"no indexed run matching 'K-T-2'\""); await tick();
  eq('a sample no longer in the store: the same, and it is not looked for again', [G.words(), G.asked().length, G.retries()], [['no plot data', 'no plot data'], 0, []]);

  // ── the store could not be read for it ──
  G = load(page); G.open('fcdur_ocv', [T1, T2]);
  G.add(T1); G.add(T2);
  [a, b] = G.asked(); a.answer(() => DOWN); b.answer(); await tick();
  const WAITS = 'Not drawn: the store could not be read just now; trying again in a moment', OVER = 'Not drawn: the store could not be read, after four tries; take the curve off the chart and add it again to try once more';
  eq('its row says so, not that it is not stored; the other is drawn', [G.rows(), G.lines()], [[[YET, 'dim', WAITS], ['died at 72 h', '', '']], 1]);
  eq('the note under the chart names it', G.note(), 'Not drawn: T-1 — the store could not be read just now; trying again in a moment.');
  eq('the reason is in the console', G.logged, ['series: ' + DOWN]);
  G.draw(); G.draw();
  eq('the chart drawn again does not ask: it waits 3 s', [G.asked().length, G.retries()], [0, [3000]]);
  await G.wait(3000);
  a = G.asked();
  eq('…then asks for it alone', [a.map(x => x.who), G.words()[0]], [[['T-1']], YET]);
  G.draw();
  eq('…once', G.asked().length, 0);
  a[0].answer(); await tick();
  eq('read this time: drawn, and nothing more is said, kept or waited for', [G.words(), G.lines(), G.note(), G.retries(), G.asked().length, G.run('CMP_FAILED.size')], [['died at 71 h', 'died at 72 h'], 2, '', [], 0, 0]);

  G = load(page); G.open('fcdur_ocv', [T1, T2]);
  G.add(T1); G.asked()[0].answer(() => DOWN); await tick();
  eq('alone on the chart, the chart points to the note', G.chart(), 'None of the samples chosen can be drawn here — the note below says why.');
  const tries = [];
  for (const ms of [3000, 10000, 30000]) { tries.push([G.retries().join(), G.words()[0]]); await G.wait(ms); a = G.asked(); tries.push(a.length); a[0].answer(() => DOWN); await tick(); }
  eq('asked for again after 3, 10 and 30 s, while it fails', tries, [['3000', YET], 1, ['10000', YET], 1, ['30000', YET], 1]);
  eq('…then no more, and what to do is said', [G.rows(), G.note(), G.retries()], [[[NOT, 'dim', OVER]], 'Not drawn: T-1 — ' + OVER.slice(11) + '.', []]);
  G.run("cmpToggleStep('K-T-1', CMP_WHOLE)");
  eq('hidden, it is not named in the note', G.note(), '');
  G.run("cmpToggleStep('K-T-1', CMP_WHOLE)");
  G.draw(); G.add(T2);
  eq('drawn again, with another added: only the other is asked for', G.asks.map(x => x.who), [['T-2']]);
  G.asked()[0].answer(); await tick();
  G.take(T1); G.add(T1);
  eq('taken off and put back, it is asked for at once', [G.asks.map(x => x.who), G.words()[1]], [[['T-1']], 'loading…']);
  G.asked()[0].answer(() => DOWN); await tick();
  eq('…with its tries before it again', [G.words()[1], G.retries()], [YET, [3000]]);
  G.take(T1); await G.wait(3000);
  eq('off the chart when its wait is up: not asked for', G.asked().length, 0);

  // ── typed in meanwhile ──
  G = load(page); G.open('fcdur_ocv', [T1, T2]);
  G.add(T1); G.asked()[0].answer(() => DOWN); await tick();
  const box = G.all('#view-compare .cmp-range')[1]; box.defaultValue = ''; box.value = '4'; G.doc.activeElement = box;
  await G.wait(3000);
  eq('its wait up while a range is half typed: it waits a second at a time', [G.asked().length, G.retries()], [0, [1000]]);
  await G.wait(1000); eq('…and another', [G.asked().length, G.retries()], [0, [1000]]);
  G.doc.activeElement = G.doc.body; await G.wait(1000);
  eq('…and is asked for once the box is left', [G.asked().map(x => x.who), G.retries()], [[['T-1']], [120000]]);

  // ── asked for afresh ──
  G = load(page); G.open('fcdur_ocv', [T1, T2]);
  G.add(T1); G.asked()[0].answer(() => DOWN); await tick();
  G.run("cmpSetType('fcdur_ocv')");
  eq('the type clicked again asks at once', G.asks.map(x => x.who), [['T-1']]);
  G.asked()[0].answer(() => DOWN); await tick();
  G.run('cmpSetType(CP_TYPE)'); G.asked(); G.run("cmpSetType('fcdur_ocv')");
  eq('so does coming back from the custom plot, its wait not up', G.asked().map(x => x.who), [['T-1']]);

  // ── a wait of before is no wait of now ──
  G = load(page); G.open('fcdur_ocv', [T1, T2]);
  G.add(T1); G.asked()[0].answer(() => DOWN); await tick();
  G.take(T1); G.add(T1); G.asked()[0].answer(() => DOWN); await tick();
  const first = G.waits.find(w => w[0] === 3000); G.waits.splice(G.waits.indexOf(first), 1); first[1](); await tick();
  eq('taken off and put back, it waits from its new failure, not its old one', [G.asked().length, G.retries()], [0, [3000]]);
  G = load(page); G.open('fcdur_ocv', [T1, T2, T3]);
  G.add(T1); G.add(T2); G.asked().forEach(x => x.answer(() => DOWN)); await tick();
  eq('two that failed apart wait apart', G.retries(), [3000, 3000]);
  G = load(page); G.open('polcurve', [P1, P2]);
  G.run("cmpToggleAll('K-P-1')"); G.asked()[0].answer(() => DOWN); await tick();
  eq('two that failed together wait together', G.retries(), [3000]);
  await G.wait(3000);
  eq('…and are asked for together', G.asks.map(x => x.who), [['P-1 b5', 'P-1 c5']]);

  // ── the whole request ──
  G = load(page); G.open('polcurve', [P1, P2]);
  G.run("cmpToggleAll('K-P-1')"); G.asked()[0].send(200, null); await tick();
  eq('an empty answer is one that failed', [G.words(), G.retries(), G.logged], [[YET, YET], [3000], ['series: an empty answer']]);
  const failing = [['refused by the server', x => x.send(502, { detail: 'no' }), 'HTTP 502'], ['lost on the way', x => x.lost(), 'Failed to fetch'], ['answered with something else', x => x.send(200, undefined), 'not JSON']];
  for (const [what, how, why] of failing) {
    G = load(page); G.open('polcurve', [P1, P2]);
    G.run("cmpToggleAll('K-P-1')"); how(G.asked()[0]); await tick();
    eq(`a request ${what}: its curves wait to be asked for again, and it is not asked at once`, [G.words(), G.asked().length, G.retries(), G.logged], [[YET, YET], 0, [3000], ['series: ' + why]]);
  }
  eq('the note names each by its step', G.note(), 'Not drawn: P-1 · b5, P-1 · c5 — the store could not be read just now; trying again in a moment.');
  G = load(page); G.open('polcurve', MANY);
  G.ctxKeys = MANY.map(r => r.bin_id); G.run(`(${JSON.stringify(G.ctxKeys)}).forEach(k => CMP_SEL.set(k, new Set(['b5']))); cmpRender()`);
  [a, b] = G.asked();
  eq('more than 64 are asked for in two requests', [a.sels.length, b.sels.length], [64, 6]);
  a.answer(); b.send(504, {}); await tick();
  eq('…and one that fails costs only its own', [G.words().filter(w => w === YET).length, G.words().filter(w => w === '80 °C · 100 % RH').length], [6, 64]);

  // ── a request that is never answered ──
  G = load(page); G.open('fcdur_ocv', [T1, T2]);
  G.add(T1);
  eq('an answer is waited for two minutes', G.retries(), [120000]);
  G.asked(); await G.wait(120000);
  eq('none by then: as one that failed, to be asked for again', [G.words(), G.asked().length, G.retries(), G.logged], [[YET], 0, [3000], ['series: no answer']]);
  await G.wait(3000); G.asked()[0].answer(); await tick();
  eq('…and drawn when it is answered', [G.words(), G.retries()], [['died at 71 h'], []]);

  // ── against RH cycles: a test's cycles are read beside its trace ──
  G = load(page); G.open('fcdur_ocv', [T1, T2]); G.run("cmpSetX('cycles')"); G.add(T1);
  const what = () => G.asked().map(x => [x.sels[0].plot_type, x]);
  let two = what();
  eq('a test and its RH cycles are asked for', two.map(x => x[0]), ['fcdur_rh_cycles', 'fcdur_ocv_vs_time']);
  two.forEach(([, x]) => x.answer(() => DOWN)); await tick();
  await G.wait(3000); two = what();
  eq('neither could be read: the test is asked for again', two.map(x => x[0]), ['fcdur_ocv_vs_time']);
  two[0][1].answer(); await tick(); two = what();
  eq('…and its cycles with it', [two.map(x => x[0]), G.chart()], [['fcdur_rh_cycles'], 'Loading curves…']);
  two[0][1].answer(); await tick();
  eq('…which draw it', [G.words(), G.lines(), G.note()], [['died at 71 h'], 1, '']);

  // ── an activation step drawn after its sample's earlier ones ──
  const A1 = run('A-1', 'Fuel Cell Full Analysis', ['b1', 'b2'].map(step => ({ Analysis: 'activation', step, Conditions: {}, key_values: { j_max: 1 } })));
  const starts = () => G.all('#cmpChart .ln').length && G.run("['b1', 'b2'].map(s => cmpActOffset('K-A-1', s))");
  G = load(page); G.open('activation', [A1]); G.add(A1, 'b1'); G.add(A1, 'b2');
  [a, b] = G.asked(); b.answer(); await tick();
  eq('its answer in first, a step waits for the one it starts after: not drawn, nor exported, where it does not belong', [G.words(), G.lines(), G.chart(), G.el('cmpExport').disabled], [['loading…', 'loading…'], 0, 'Loading curves…', true]);
  a.answer(); await tick();
  eq('…and both are drawn once that is in, the second from where the first ends', [starts(), G.words()], [[0, 10], ['—', '—']]);
  eq('…and so compared', await G.compare(), [['activation_b1', 0], ['activation_b2', 10]]);
  G = load(page); G.open('activation', [A1]); G.add(A1, 'b1'); G.add(A1, 'b2');
  G.asked()[0].answer(); await tick();
  eq('the first’s answer in first, it is drawn: it waits for none after it', [G.words(), G.lines() > 0], [['—', 'loading…'], true]);
  G = load(page); G.open('activation', [A1]); G.add(A1, 'b1'); G.add(A1, 'b2');
  [a, b] = G.asked(); a.answer(() => DOWN); b.answer(); await tick();
  eq('the first not read, neither is drawn, and both say why', [G.words(), G.lines(), G.note()], [[YET, YET], 0, 'Not drawn: A-1 · b1, A-1 · b2 — the store could not be read just now; trying again in a moment.']);
  eq('…in an export too, which has nothing to compare', [G.image(), await G.compare()], [[['A-1', 'b1 · not drawn: could not be read'], ['A-1', 'b2 · not drawn: could not be read']], null]);
  G.run("CMP_OPT.ajoin = false; cmpRender()");
  eq('unjoined, the second starts at 0 whatever becomes of the first', [G.words(), G.lines() > 0], [[YET, '—'], true]);
  G.run("CMP_OPT.ajoin = true; cmpRender()"); await G.wait(3000); G.asked()[0].answer(); await tick();
  eq('read this time, both are drawn', [starts(), G.words()], [[0, 10], ['—', '—']]);
  G = load(page); G.open('activation', [A1]); G.add(A1, 'b2'); G.asked()[0].answer(); await tick(); G.add(A1, 'b1');
  eq('one drawn at 0 waits when an earlier one is added', [G.words(), G.lines()], [['loading…', 'loading…'], 0]);
  G.asked()[0].answer(() => 'none'); await tick();
  eq('…which, with no figure stored, adds nothing', [G.words(), G.lines() > 0, starts()], [['no plot data', '—'], true, [0, 0]]);
  G.run("CMP_SEL.get('K-A-1').add('b0'); cmpRender()");
  eq('a step chosen that the sample no longer has holds nothing up', [G.words(), G.asked().length], [['no plot data', '—'], 0]);
  G = load(page); G.open('activation', [A1]); G.run("CMP_STATS = [{ type: 'activation', name: 'Mean', ids: ['K-A-1::b0'], axis: 'y', spread: 'sd', visible: true, members: false }]"); G.add(A1, 'b2');
  G.asked().forEach(x => x.answer(s => (s.step === 'b0' ? DOWN : 'stored'))); await tick();
  eq('one in a mean shown is waited for as well', G.words().slice(-1), [YET]);

  // ── an export while some are not drawn ──
  G = load(page); G.open('fcdur_ocv', [T1, T2, T3]); G.add(T1); G.add(T2); G.add(T3);
  [a, b, c] = G.asked(); a.answer(); b.answer(() => DOWN); await tick();
  const image = () => G.image().map(([n, w]) => [n, w.replace(/^.*?(?= · not drawn|$)/, '')]);
  eq('the exported image says what it does not draw, and why', image(), [['T-1', ''], ['T-2', ' · not drawn: could not be read'], ['T-3', ' · not drawn: still loading']]);
  c.answer(() => 'none'); await tick();
  eq('…and what is not stored', [image()[2], (await G.compare()).length], [['T-3', ' · not drawn: no plot data'], 1]);

  // ── an answer that leaves one out ──
  G = load(page); G.open('polcurve', [P1]);
  G.run("cmpToggleAll('K-P-1')"); G.asked()[0].answer(s => (s.step === 'b5' ? 'stored' : 'silent')); await tick();
  eq('one the answer leaves out is not asked for in a loop', [G.words(), G.asked().length, G.retries()], [['80 °C · 100 % RH', YET], 0, [3000]]);

  // ── another type, the custom plot, a saved view, a sample stored again ──
  G = load(page); G.open('fcdur_ocv', [T1, T2]);
  G.add(T1);
  G.run("cmpSetType('fcdur_hfr')");
  eq('another type shown while it is on its way: that type’s plot is asked for', G.asks.map(x => x.sels[0].plot_type), ['fcdur_ocv_vs_time', 'fcdur_hfr_vs_time']);
  [a, b] = G.asked(); a.answer(() => DOWN); await tick();
  eq('the first failing is no failure of this one', [G.words(), G.asked().length], [['loading…'], 0]);
  b.answer(() => 'none'); await tick();
  eq('…which is answered for itself', [G.words(), G.asked().length], [['no plot data'], 0]);
  G.run("cmpSetType('fcdur_ocv')");
  eq('coming back asks for it at once', [G.asks.map(x => x.sels[0].plot_type), G.words()], [['fcdur_ocv_vs_time'], ['loading…']]);
  G.asked()[0].answer(() => DOWN); await tick();
  G.run("CMP_STATS = [{ ids: ['K-T-1::' + CMP_WHOLE, 'K-T-2::' + CMP_WHOLE] }]; cmpSetType(CP_TYPE)"); G.asked(); await G.wait(3000);
  eq('its wait up with the custom plot shown, which reads for itself: nothing is asked for, an old view’s mean of no type neither', G.asked().length, 0);
  G.run('CMP_STATS = []');
  G.run("cmpSetType('fcdur_ocv')");
  eq('…and coming back from it asks', G.asked().map(x => x.who), [['T-1']]);
  G = load(page); G.open('fcdur_ocv', [T1, T2]);
  G.add(T1); G.run("cmpWriteViews({ mine: { type: 'fcdur_ocv', sel: { 'K-T-1': [CMP_WHOLE] }, opt: {} } })");
  G.asked()[0].answer(() => DOWN); await tick();
  G.run("cmpLoadView('mine')");
  eq('a saved view opened asks for what could not be read', G.asked().map(x => x.who), [['T-1']]);
  G = load(page); G.open('fcdur_ocv', [T1, T2]);
  G.add(T1); a = G.asked()[0]; G.run("viewForgetRuns(['K-T-1']); cmpRender()");
  eq('a sample stored again while it is on its way is not asked for twice at once', G.asked().length, 0);
  a.answer(); await tick();
  eq('…and what was on its way, of its old record, is not kept: it is asked for again', [G.asks.map(x => x.who), G.words()], [[['T-1']], ['loading…']]);
  G.asked()[0].answer(() => DOWN); await tick();
  G.run("viewForgetRuns(['K-T-1']); cmpRender()");
  eq('stored again after it could not be read: asked for at once', G.asked().map(x => x.who), [['T-1']]);

  // ── electrolyzers: a curve and its iR corrections are one ──
  G = load(page); G.open('elx_pc', [E1]);
  G.run("cmpToggleAll('K-E-1')"); a = G.asked()[0];
  eq('a pol curve is asked for with its iR corrections', a.sels.map(s => [s.step, s.plot_type]), [['a1', 'elx_polcurve'], ['a1', 'elx_ir_correction'], ['b1', 'elx_polcurve'], ['b1', 'elx_ir_correction']]);
  eq('…loading, each says so', G.words(), ['loading…', 'loading…']);
  a.answer(s => (s.plot_type === 'elx_ir_correction' ? 'none' : 'stored')); await tick();
  eq('drawn with no correction stored', [G.words().map(w => w.split(' · ')[0]), G.lines()], [['80 °C', '80 °C'], 2]);
  G = load(page); G.open('elx_pc', [E1]);
  G.run("cmpToggleAll('K-E-1')"); G.asked()[0].answer(s => (s.step === 'b1' ? 'stored' : s.plot_type === 'elx_polcurve' ? 'stored' : DOWN)); await tick();
  eq('one whose corrections could not be read waits for them; the other is drawn', [G.rows()[0], G.words()[1].split(' · ')[0], G.lines()], [['not drawn: ' + YET, 'dim', WAITS], '80 °C', 1]);
  G.asked(); G = load(page); G.open('elx_pc', [E1]);
  G.run("cmpToggleAll('K-E-1')"); G.asked()[0].answer(s => (s.plot_type === 'elx_polcurve' ? DOWN : 'none')); await tick();
  eq('so does one whose curve could not be read, with no corrections stored', G.words(), Array(2).fill('not drawn: ' + YET));
  G = load(page); G.open('elx_pc', [E1]);
  G.run("cmpToggleAll('K-E-1')"); G.asked()[0].answer(s => (s.step === 'b1' ? 'stored' : s.plot_type === 'elx_polcurve' ? 'stored' : DOWN)); await tick();
  await G.wait(3000);
  eq('…asked for whole', G.asked().map(x => x.sels.map(s => [s.step, s.plot_type])), [[['a1', 'elx_polcurve'], ['a1', 'elx_ir_correction']]]);
  G = load(page); G.open('elx_pc', [E1]);
  G.run("cmpToggleAll('K-E-1')"); G.asked()[0].answer(() => 'none'); await tick();
  eq('one with neither stored says so', G.rows()[0], ['no plot data', 'dim', 'No plot data stored for this cell']);

  // ── means ──
  G = load(page); G.open('polcurve', [P1, P2]);
  const mean = "CMP_STATS = [{ type: 'polcurve', name: 'Mean', ids: ['K-P-1::b5', 'K-P-2::b5'], axis: 'x', spread: 'sd', visible: true, members: false }]; cmpRender()";
  const badge = () => G.all('#cmpCurves .cmp-badge').map(e => e.textContent);
  G.run(mean);
  eq('a mean’s curves are read though none is on the chart; it is loading, and so is the chart', [G.asks.map(x => x.who), badge(), G.chart()], [[['P-1 b5', 'P-2 b5']], ['loading…'], 'Loading curves…']);
  G.asked()[0].answer(s => (s.key === 'K-P-1' ? 'stored' : DOWN)); await tick();
  eq('one that could not be read is said in its badge', badge(), ['mean of 2 — could not be read']);
  await G.wait(3000); G.asked()[0].answer(() => 'none'); await tick();
  eq('…and one not stored', badge(), ['mean of 2 — no plot data']);
  G = load(page); G.open('polcurve', [P1, P2]); G.run(mean); G.asked()[0].answer(); await tick();
  eq('both read: the mean is drawn', [badge(), G.chart(), G.note()], [['mean of 2'], 'drawn', '']);
  G = load(page); G.open('polcurve', [P1, P2]);
  G.run(mean.replace("'K-P-2::b5'", "'K-P-2::b5', 'K-P-1::c5'")); G.asked()[0].answer(s => (s.step === 'c5' ? DOWN : 'stored')); await tick();
  eq('a mean of the two read of three: the third is named in the note', [badge(), G.note()], [['mean of 2'], 'Not drawn: P-1 · c5 — the store could not be read just now; trying again in a moment.']);
  G.run("cmpToggleAdd('K-P-1', 'c5')");
  eq('…once, though it is on the chart as well', G.note(), 'Not drawn: P-1 · c5 — the store could not be read just now; trying again in a moment.');
  G.run("CMP_SEL = new Map(); cmpToggleStat(0)");
  eq('…and not of a mean that is hidden', G.note(), '');

  G = load(page); G.open('polcurve', [P1, P2]);
  G.run(mean); G.asked()[0].answer(s => ({ y: s.key === 'K-P-1' ? [0.9, 0.8, 0.75] : [0.5, 0.4, 0.3] })); await tick();
  eq('two read that share no range: said, not that they are not stored', badge(), ['mean of 2 — no overlapping range']);
  G = load(page); G.open('fcdur_ocv', [P1, P2, T1]); G.run(mean);
  eq('a mean of another type is not read for, nor waited for by a chart with nothing on it', [G.asked().length, G.chart()], [0, 'No curves selected — add one below.']);
  const Q = ['Q-1', 'Q-2', 'Q-3'].map(n => run(n, 'Fuel Cell Full Analysis', [{ Analysis: 'eis', step: 'b5', Conditions: { T_C: 80 }, key_values: { HFR: 0.05 } }]));
  G = load(page); G.open('eis', Q); G.run("CMP_STATS = [{ type: 'eis', name: 'Mean', ids: ['K-Q-1::b5', 'K-Q-2::b5', 'K-Q-3::b5'], axis: 'x', spread: 'sd', visible: true, members: false }]; cmpRender()");
  G.asked()[0].answer(s => (s.key === 'K-Q-3' ? DOWN : 'stored')); await tick();
  eq('a mean of spectra is of those read, and the note names the other', [badge(), G.note()], [['mean of 2'], 'Not drawn: Q-3 · b5 — the store could not be read just now; trying again in a moment.']);

  // ── the curves picked for a mean ──
  G = load(page); G.open('polcurve', [P1, P2]);
  const pick = "CMP_PICKING = true; CMP_PICKED = new Set(['K-P-1::b5', 'K-P-2::b5']); cmpRunStats()";
  G.run(pick); G.asked()[0].answer(s => (s.key === 'K-P-1' ? 'stored' : DOWN)); await tick();
  eq('picked off the chart and not read: said, and the window stays shut', [G.said, G.el('cmpStatModal').classList.contains('show')], [['Could not read those curves: ' + DOWN], false]);
  G.said.length = 0; G.run(pick);
  eq('…tried again, only that one is asked for', G.asks.map(x => x.who), [['P-2 b5']]);
  G.asked()[0].answer(); await tick();
  eq('…and the window opens on both', [G.said, G.el('cmpStatModal').classList.contains('show'), G.el('cmpStatAdd').disabled], [[], true, false]);

  G = load(page); G.open('polcurve', [P1, P2]); G.run(pick); a = G.asked()[0];
  G.run("viewForgetRuns(['K-P-1'])"); a.answer(); await tick();
  eq('one stored again while they were on their way: asked for again, nothing kept of the old', [G.asks.map(x => x.who), G.run('CMP_SERIES.size'), G.el('cmpStatModal').classList.contains('show')], [[['P-1 b5', 'P-2 b5']], 0, false]);

  // ── by step, where a row is a curve and not a sample ──
  G = load(page); G.open('polcurve', [P1, P2]); G.run("grpSetBy('step')");
  G.run("cmpToggleAll('K-P-1')"); G.add(P2, 'b5');
  const said = () => G.all('#cmpCurves .cmp-strow').map(r => (r.querySelector('.cond') || { textContent: '' }).textContent);
  eq('grouped by step, a row says it is loading', said(), ['loading…', 'loading…', 'loading…']);
  [a, b] = G.asked(); a.answer(s => (s.step === 'b5' ? 'stored' : DOWN)); b.answer(() => 'none'); await tick();
  eq('…and what became of it', said(), ['', 'no plot data', YET]);
}

// ── what the checks must catch: [what goes wrong, its words on the page, what they become] ──
const BREAKS = [
  ['asked for again while on its way', '!CMP_SERIES.has(ck) && !CMP_ASKED.has(ck)\n', '!CMP_SERIES.has(ck)\n'],
  ['never asked for again', "want.forEach(ck => CMP_ASKED.delete(ck));\n  // A sample stored", "// A sample stored"],
  ['a failure asked for on every redraw', '(!CMP_FAILED.has(ck) || CMP_FAILED.get(ck).due)', 'true'],
  ['a failure never asked for again', '(!CMP_FAILED.has(ck) || CMP_FAILED.get(ck).due)', '!CMP_FAILED.has(ck)'],
  ['a failure taken for not stored', "if (m.reason === 'no stored plot data' || /no indexed run/.test(m.reason)) return true;", 'return true;'],
  ['not stored taken for a failure', "if (m.reason === 'no stored plot data' || ", 'if ('],
  ['a sample gone looked for again', " || /no indexed run/.test(m.reason)) return true;", ') return true;'],
  ['no wait set', 'waits.forEach((marks, wait) => setTimeout(function due() {', '[].forEach((marks, wait) => setTimeout(function due() {'],
  ['a wait up that asks for nothing', '    marks.forEach(m => { m.due = true; });\n    cmpLoadSeries();', '    marks.forEach(m => { m.due = true; });'],
  ['a wait that is up for none', 'marks.forEach(m => { m.due = true; });', ''],
  ['a wait for every failure', 'marks.forEach(m => { m.due = true; });', 'CMP_FAILED.forEach(m => { m.due = true; });'],
  ['tried for ever', 'wait = CMP_RETRY_MS[tries - 1];', 'wait = CMP_RETRY_MS[tries - 1] || 30000;'],
  ['the same wait each time', 'wait = CMP_RETRY_MS[tries - 1];', 'wait = tries < 4 ? 3000 : 0;'],
  ['a wait a curve', 'waits.set(wait, [...(waits.get(wait) || []), mark]);', 'waits.set(wait, [mark]);'],
  ['put back, it is still given up', "[...CMP_FAILED.keys()].forEach(ck => { if (!need.has(ck)) CMP_FAILED.delete(ck); });\n", ''],
  ['read at last, still marked', 'if (!unread.has(ck)) CMP_FAILED.delete(ck);', ''],
  ['one left out asked for in a loop', "if (!CMP_SERIES.has(ck) && !unread.has(ck)) unread.set(ck, 'not answered');", ''],
  ['a failed request asked for in a loop', ".catch(e => ({ missing: ask.map(a => ({ ...a, reason: e.message })) }))", '.catch(e => ({}))', "if (!CMP_SERIES.has(ck) && !unread.has(ck)) unread.set(ck, 'not answered');", ''],
  ['its reason lost', "reason: e.message }", "reason: 'failed' }"],
  ['refused taken for an answer', "    if (!r.ok) throw new Error('HTTP ' + r.status);\n    const d = await r.json();", '    const d = await r.json();'],
  ['an empty answer taken for one', "    if (!d) throw new Error('an empty answer');\n", ''],
  ['a request that failed not caught', ".catch(e => ({ missing: ask.map(a => ({ ...a, reason: e.message })) }))", ''],
  ['nothing in the console', "if (unread.size) console.error('series:', [...new Set(unread.values())].join('; '));", ''],
  ['kept of an old record', "if (epoch === CMP_EPOCH) cmpFailed(want, cmpFileUnits(type, d));", 'cmpFailed(want, cmpFileUnits(type, d));'],
  ['stored again, still waiting', "  [...CMP_FAILED.keys()].forEach(id => { if (theirs(id)) CMP_FAILED.delete(id); });\n", ''],
  ['the type clicked again, still waiting', "  if (k === CP_TYPE) CP_FAILED.clear();\n  CMP_FAILED.clear();\n", '  if (k === CP_TYPE) CP_FAILED.clear();\n'],
  ['tried while a range is typed', "    if (viewEditing()) { setTimeout(due, 1000); return; }\n", ''],
  ['given up on for a range half typed', 'if (viewEditing()) { setTimeout(due, 1000); return; }', 'if (viewEditing()) return;'],
  ['picked, stored again, and the old kept', '    if (epoch !== CMP_EPOCH) return cmpRunStats();\n', ''],
  ['a joined step drawn at 0 meanwhile', "if (CMP_TYPE !== 'activation' || !CMP_OPT.ajoin || !here(step)) return step;", 'return step;'],
  ['an unjoined one held up', "if (CMP_TYPE !== 'activation' || !CMP_OPT.ajoin || !here(step))", "if (CMP_TYPE !== 'activation' || !here(step))"],
  ['held up by a step that is gone', "!here(s) && (has.has(s) || !(on && on.has(s)))", '!here(s)'],
  ['not by one in a mean', "!here(s) && (has.has(s) || !(on && on.has(s)))", '!here(s) && has.has(s)'],
  ['held up by a later one', "cmpActBefore(key, step).find(s => !here(s)", "[...cmpActSteps(key)].find(s => !here(s)"],
  ['the first’s failure said as the second’s own', "CMP_TYPE + '::' + cmpWaitsFor(key, step))).last", "CMP_TYPE + '::' + step)) || {}).last", "const cmpUnread = (key, step) => (CMP_FAILED", "const cmpUnread = (key, step) => ((CMP_FAILED", "  ? 'could not be read' : 'could not be read yet');", "  !== undefined ? 'could not be read yet' : 'could not be read');"],
  ['the server given what is not drawn', "if (CMP_HIDDEN.has(cmpKey(u.key, u.step)) || cmpStateOf(u.key, u.step)) return;", 'if (CMP_HIDDEN.has(cmpKey(u.key, u.step))) return;'],
  ['an image silent on one loading', ": state === 'loading' ? 'still loading'\n", ": state === 'loading' ? ''\n"],
  ['an image silent on one not read', "      : state ? 'could not be read' : cmpUndrawn(u.key, sr);", '      : cmpUndrawn(u.key, sr);'],
  ['an image silent on one not stored', "const why = state === 'none' ? 'no plot data' :", "const why = state === 'none' ? '' :"],
  ['a view opened, still waiting', "  CMP_TYPE = CMP_TYPES[v.type] ? v.type : CMP_TYPE;\n  CMP_FAILED.clear();\n", '  CMP_TYPE = CMP_TYPES[v.type] ? v.type : CMP_TYPE;\n'],
  ['asked for by a retry with the custom plot on', '  if (CMP_TYPE === CP_TYPE) return;     // a retry', '  // a retry'],
  ['filed under the type shown now', "const want = [...need.keys()].filter(", "const want = [...need.keys()].map(ck => ck).filter(", 'cmpFailed(want, cmpFileUnits(type, d));', 'cmpFailed(want, cmpFileUnits(CMP_TYPE, d));'],
  ['loading said as before', "state === 'loading' ? 'loading…' : why;", "why;"],
  ['a failure said as not stored', "const state = cmpStateOf(k, u.step), nodata = state === 'none';", "const state = cmpStateOf(k, u.step), nodata = state === 'none' || state === 'failed';"],
  ['loading dimmed', "${off || nodata || why ? ' off' : ''}", "${off || not ? ' off' : ''}"],
  ['a failure undimmed', "${off || nodata || why ? ' off' : ''}", "${off || nodata || (why && state !== 'failed') ? ' off' : ''}"],
  ['a cell loading said as drawn', "${escapeHtml(why ? 'not drawn: ' + why : not\n", "${escapeHtml(why ? 'not drawn: ' + why : (nodata ? not : '')\n"],
  ['a failure not in the note', "if (cmpStateOf(u.key, u.step)) { unread(u.key, u.step); return; }", 'if (cmpStateOf(u.key, u.step)) return;'],
  ['a hidden one in the note', "    if (CMP_HIDDEN.has(cmpKey(u.key, u.step))) return;\n    const sr = CMP_SERIES.get(cmpKey(u.key, CMP_TYPE + '::' + u.step));\n    if (cmpStateOf", "    const sr = CMP_SERIES.get(cmpKey(u.key, CMP_TYPE + '::' + u.step));\n    if (cmpStateOf"],
  ['the note without the step', "run && run.sample_name) + (whole ? '' : ` · ${step}`);", 'run && run.sample_name);'],
  ['all on their way in the note', "    if (cmpStateOf(key, step) !== 'failed') return;\n    const why = cmpUnread(key, step)", "    const why = 'could not be read yet'"],
  ['a mean’s member not in the note', ".forEach(st => (st.ids || []).forEach(id => unread(...id.split('::'))));", ';'],
  ['one named twice in the note', 'if (!undrawn.get(why).includes(name)) undrawn.get(why).push(name);', 'undrawn.get(why).push(name);'],
  ['a hidden mean’s in the note', "CMP_STATS.filter(st => st.type === CMP_TYPE && st.visible)\n    .forEach(st => (st.ids", "CMP_STATS.filter(st => st.type === CMP_TYPE)\n    .forEach(st => (st.ids"],
  ['no answer waited for for ever', 'setTimeout(() => stop.abort(new Error(\'no answer\')), CMP_ASK_MS)', '0'],
  ['an answer that came given up on', '    clearTimeout(late);', ''],
  ['given up on, and nobody told', 'signal: stop.signal,', ''],
  ['its RH cycles not asked for again', 'if (CMP_CYC.get(key) === false) CMP_CYC.delete(key);', ''],
  ['the last failure said as the others', "last: !wait }", 'last: false }'],
  ['the others said as the last', "last: !wait }", 'last: true }'],
  ['the chart says nothing is chosen while it loads', "${cmpLoading() || CMP_CYC_ASKED.size ? 'Loading curves…'", "${CMP_CYC_ASKED.size ? 'Loading curves…'"],
  ['the chart silent on a mean loading', "\n  || CMP_STATS.some(st => st.type === CMP_TYPE && cmpMemberStates(st).includes('loading'));", ';'],
  ['loading while it waits to try again', "return CMP_FAILED.has(ck) ? 'failed' : 'loading';", "return CMP_FAILED.has(ck) && CMP_FAILED.get(ck).last ? 'failed' : 'loading';"],
  ['a mean silent on a failure', "cmpMemberStates(st).includes('failed') ? 'could not be read'", "false ? 'could not be read'"],
  ['no shared range said as not stored', "cmpMemberStates(st).includes('none') ? 'no plot data' : 'no overlapping range'", "'no plot data'"],
  ['another type’s mean waited for', "CMP_STATS.some(st => st.type === CMP_TYPE && cmpMemberStates", "CMP_STATS.some(st => cmpMemberStates"],
  ['a spectrum not read stops its mean', "const parts = rows.map(r => cmpEisParam(CMP_SERIES.get(cmpKey(r.key, CMP_TYPE + '::' + r.step))));", "const parts = stat.ids.map(id => cmpEisParam(CMP_SERIES.get(cmpKey(id.split('::')[0], CMP_TYPE + '::' + id.split('::')[1]))));"],
  ['a mean never loading', "cmpMemberStates(st).includes('loading') ? 'loading…'", "false ? 'loading…'"],
  ['a mean’s curves not read', '      if (key && step) add(key, step);\n', ''],
  ['another type’s means read', 'if (st.type && st.type !== type) return;', 'if (st.type && st.type === type) return;'],
  ['a cell not read said as not stored', 'units.forEach((u, k) => { if (!unread.has(k)) CMP_SERIES', 'units.forEach((u, k) => { if (!unread.has(k) || !u.main) CMP_SERIES'],
  ['a cell half read is drawn', 'if (!unread.has(k)) CMP_SERIES.set(k, u.main', 'CMP_SERIES.set(k, u.main'],
  ['picked, not read, and the window opened', "if (unread.size) { alert('Could not read those curves: ' + [...unread.values()][0]); return; }", ''],
  ['grouped, a row silent on it', "const said = !at || elx ? '' : not || cmpActNote", "const said = !at || elx ? '' : cmpActNote"],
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
