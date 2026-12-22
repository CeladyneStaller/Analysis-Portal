/* Offline harness for Analysed by (app/templates/index.html; December 9, 2026): sorting and filtering by who analysed a
   sample, in Recall, Comparisons and Trends. The page's own functions, taken from its source and run headless: whose a
   sample is and how its cell reads (ownKeys, ownCell, ownCellHtml), the list to tick and its words (ownOptions,
   ownText, ownPopHtml), the order (ownCompare, ownSortRows, sortRuns, setSort), and each tab's controls over a small
   stand-in for the document: Recall's filter, chip and column, Comparisons' and Trends' lists. Then small breaks of them
   that these checks must catch. Every name and number is invented.

   Run:  node scripts/helpers/test_page_owners.js */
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

// ── a small stand-in for the document: elements by id, with the few things these functions touch ──────────────────
function makeDoc() {
  const els = {};
  const el = id => els[id] || (els[id] = {
    id, innerHTML: '', textContent: '', value: '', hidden: false, style: {}, dataset: {},
    _cls: new Set(), _opts: {},
    classList: {
      toggle(c, on) { const e = els[id]; if (on === undefined ? !e._cls.has(c) : on) e._cls.add(c); else e._cls.delete(c); },
      add(c) { els[id]._cls.add(c); }, remove(c) { els[id]._cls.delete(c); },
      contains(c) { return els[id]._cls.has(c); },
    },
    setAttribute(k, v) { els[id]['attr:' + k] = v; },
    querySelector(sel) {
      const m = /^option\[value="(\w*)"\]$/.exec(sel);
      if (!m) return null;
      const e = els[id];
      return e._opts[m[1]] || (e._opts[m[1]] = { value: m[1], hidden: false });
    },
    querySelectorAll() { return []; },
    getBoundingClientRect() { return els[id]._rect || { right: 0 }; },
  });
  return { els, el, getElementById: id => (id in els ? els[id] : null),
           querySelectorAll: () => [] };
}

const CONSTS = ['LK_MONTHS', 'FILTER_FIELDS', 'ownWhen', 'SB_SIDES', 'BF_ROWS', 'BF_KEYS', 'BF_RANGE'];
const FNS = ['escapeHtml', 'escapeAttr', 'lkDate', 'lkAnd', 'lkSome', 'lkPerson', 'lkClaims', 'lkBy', 'lkStrip',
             'ownKeys', 'ownPasses', 'ownCell', 'ownCellHtml', 'ownOptions', 'ownText', 'ownPopHtml', 'ownCompare',
             'ownSortRows', 'sortRuns', 'setSort', 'vfOwnSync', 'vfRenderBy', 'vfToggleBy', 'vfSetBy', 'renderFilterChips',
             'cmpSortHow', 'cmpSyncBy', 'cmpToggleBy', 'cmpSetBy', 'cmpClearFilter', 'cmpClearFilters', 'trShownRuns',
             'trSyncBy', 'trToggleBy', 'trSetBy', 'renderViewRuns', 'vfTogglePop', 'ownPlacePop', 'vfToggleByPop',
             'cmpToggleByPop', 'trToggleByPop', 'ownFillPop', 'ownKeyOpen', 'blankWhy',
             'sbKey', 'bfName', 'bfRangeEnd', 'bfRanged', 'bfText', 'bfOrder', 'bfRead', 'bfTicked', 'bfChips'];       // Cell build's chips (test_page_build_filter.js)

// Each load gets its own globals; `set` writes them, `get` reads them.
function load(page, doc) {
  const src = `
    var LK_ME = null, _viewPeople = {}, VF_BY = new Set(), VF_BUILD = new Map(), VF_CLAIM = false, VF_TICKS = new Set(), VF_CLAIMED = null;
    var VF_ANALYSES = new Set(), VF_COLS = null, VF_COND = {}, _viewRuns = [], _vfRows = [];
    var CF = { stand: '', step: '', cond: '', has: '', by: new Set(), build: new Map(), sort: '' }, CF_COND = {};
    var TR_BY = new Set(), TR_SORT = '', TR_ACTIVE = null;
    let _sortKey = null, _sortDir = -1;
    var LK_ICON_USER_PLUS = '<svg/>';
    var calls = [];
    function applyViewFilters() { calls.push('apply'); }
    function cmpRenderPick() { calls.push('pick'); }
    function trRender() { calls.push('trends'); }
    function cmpSyncCondPop() { calls.push('condpop'); }
    function cmpCondKey() { return 'polcurve'; }
    function standMatches(s, sel) { return !sel || s === sel; }
    function trCondScope() { return null; }
    function trParts(k) { return { a: k }; }
    function vfColParts(id) { const i = id.indexOf('::'); return { analysis: id.slice(0, i), metric: id.slice(i + 2) }; }
    function metricDir() { return 1; }
    function vfActiveColumns() { return __cols; }
    function vfGrouped(cols) { return cols.length ? [{ analysis: 'ecsa', metrics: cols }] : []; }
    function anaFamily() { return 'fc'; }
    function columnExtremes() { return {}; }
    function sampleMetrics() { return {}; }
    function vfCondScope() { return undefined; }
    function vfCondCount() { return { constrained: false, total: 0, chosen: 0 }; }
    function anaLabel(a) { return a === 'ecsa' ? 'ECSA' : a; }
    function vfUnitOf() { return ''; }
    function stepWord() { return 'Step'; }
    function fmtNum(v) { return String(v); }
    function analysisStrip() { return '<i>P</i>'; }
    function runKey(r) { return r.bin_id; }
    function runDateLabel(r) { return String(r.timestamp || '').slice(0, 10); }
    function runDateTitle() { return ''; }
    var _regByName = {};
    function anaOf(a) { return a; }
    function sdCellHtml() { return '<b>build</b>'; }          // the Cell build column, test_page_details.js's
    var __cols = [];
    ${CONSTS.map(n => constSrc(page, n)).join('\n')}
    ${FNS.map(n => fnSrc(page, n)).join('\n')}
    this.out = { ${FNS.join(', ')} };
    this.set = (k, v) => { eval(k + ' = v'); };
    this.get = k => eval(k);
  `;
  const ctx = { document: doc || makeDoc(), console, window: { innerWidth: 1440 } };
  vm.runInNewContext(src, ctx);
  return ctx;
}

// A filled owner list as the browser holds it, as far as ownFillPop reads and writes it: build() makes its nodes from
// its markup, as the browser would.
function fakePop() {
  const pop = { innerHTML: '', dataset: {}, rows: [], hint: null, btn: null, body: null };
  pop.build = () => {
    pop.rows = [...pop.innerHTML.matchAll(/<label class="vf-opt own-opt([^"]*)"><input type="checkbox" data-own="([^"]*)"( checked)?[\s\S]*?<span class="vf-unit">(\d+)<\/span><\/label>/g)]
      .map(m => {
        const cls = new Set(m[1].trim().split(/\s+/).filter(Boolean));
        const box = { dataset: { own: m[2] }, checked: !!m[3] }, unit = { textContent: m[4] };
        return { cls, box, unit, classList: { toggle(c, on) { if (on) cls.add(c); else cls.delete(c); } },
                 querySelector: q => (q === 'input' ? box : q === '.vf-unit' ? unit : null) };
      });
    pop.hint = { textContent: (/<span class="vf-hint">([^<]*)<\/span><\/div><div class="vf-popbody">/.exec(pop.innerHTML) || [])[1] };
    pop.btn = { disabled: / disabled>Clear<\/button>/.test(pop.innerHTML) };
    pop.body = { querySelectorAll: q => (q === '.own-opt' ? pop.rows : []) };
  };
  pop.querySelector = q => (q === '.vf-popbody' ? pop.body : q === '.vf-pophead .vf-hint' ? pop.hint
    : q === '.vf-popfoot button' ? pop.btn : null);
  return pop;
}

// ── invented people and samples ─────────────────────────────────────────────────────────────────────────────────────
const ALEX = 'alex.kim@example.com', DANA = 'dana.ortiz@example.com', PARK = 'jin.park@example.com',
      MAYA = 'maya.lopez@example.com';
const ME = { email: ALEX, name: 'Alex Kim' };
const PEOPLE = { [ALEX]: 'Alex Kim', [DANA]: 'Dana Ortiz', [PARK]: 'Jin Park', [MAYA]: 'Maya Lopez' };
const run = (name, ts, extra) => Object.assign({ sample_name: name, timestamp: ts, bin_id: 'K-' + name,
                                                 script: 'Fuel Cell Full Analysis', stand: 'FCTS 3' }, extra || {});
const R = {
  s2: run('261209_CT9-S2-BOL', '2026-12-09T10:00:00Z', { by: [ALEX] }),
  s1: run('261208_CT9-S1-BOL', '2026-12-08T10:00:00Z', { by: [PARK, ALEX] }),
  s3: run('261205_CT9-S3-BOL', '2026-12-05T10:00:00Z', { by: [DANA], stand: 'FCTS 2' }),
  c2: run('261203_PX5-C2-Cond', '2026-12-03T10:00:00Z', { by: [ALEX, DANA], stand: 'FCTS 1' }),
  m2: run('261130_AB8-M2-BOL', '2026-11-30T10:00:00Z', { claims: [{ e: ALEX, at: '2026-12-09' }] }),
  s0: run('261124_CT9-S0-BOL', '2026-11-24T10:00:00Z'),
  sc: run('261120_CT9-S0-Cond', '2026-11-20T10:00:00Z', { claims: [{ e: DANA, at: '2026-12-08' }] }),
  a1: run('261115_GX2-A1-BOL', '2026-11-15T10:00:00Z', { by: [MAYA], claims: [{ e: PARK, at: '2026-11-16' }] }),
  a0: run('261021_GX2-A0-BOL', '2026-10-21T10:00:00Z'),
};
const RUNS = Object.values(R);
const names = rows => rows.map(r => r.sample_name);

function checks(page) {
  const C = load(page), f = C.out;

  // ── whose a sample is ──
  eq('owners: those who analysed it, then claimers', [f.ownKeys(R.s1), f.ownKeys(R.a1), f.ownKeys(R.sc)],
     [[PARK, ALEX], [MAYA, PARK], [DANA]]);
  eq('nobody: Not recorded', [f.ownKeys(R.s0), f.ownKeys({ by: [], claims: [{}] })], [[''], ['']]);
  eq('each once', f.ownKeys({ by: [DANA, DANA], claims: [{ e: DANA }] }), [DANA]);
  eq('nothing ticked passes every sample', RUNS.filter(r => f.ownPasses(r, new Set())).length, RUNS.length);
  eq('Dana\'s: analysed, claimed, or one of two', names(RUNS.filter(r => f.ownPasses(r, new Set([DANA])))),
     ['261205_CT9-S3-BOL', '261203_PX5-C2-Cond', '261120_CT9-S0-Cond']);
  eq('Not recorded', names(RUNS.filter(r => f.ownPasses(r, new Set([''])))), ['261124_CT9-S0-BOL', '261021_GX2-A0-BOL']);
  eq('me and Not recorded', names(RUNS.filter(r => f.ownPasses(r, new Set([ALEX, ''])))),
     ['261209_CT9-S2-BOL', '261208_CT9-S1-BOL', '261203_PX5-C2-Cond', '261130_AB8-M2-BOL', '261124_CT9-S0-BOL',
      '261021_GX2-A0-BOL']);
  eq('a claimer of an analysed sample counts', f.ownPasses(R.a1, new Set([PARK])), true);

  // ── how its cell reads ──
  eq('you, latest of two', f.ownCell(R.s1, ME, PEOPLE),
     { name: 'You', you: true, more: 1, claimed: false, none: false, title: 'Analysed by Alex Kim (latest) and Jin Park' });
  eq('the latest is someone else', f.ownCell(R.c2, ME, PEOPLE),
     { name: 'Dana Ortiz', you: false, more: 1, claimed: false, none: false,
       title: 'Analysed by Dana Ortiz (latest) and Alex Kim' });
  eq('a claimer', f.ownCell(R.sc, ME, PEOPLE),
     { name: 'Dana Ortiz', you: false, more: 0, claimed: true, none: false, title: 'Claimed by Dana Ortiz' });
  eq('your claim', [f.ownCell(R.m2, ME, PEOPLE).name, f.ownCell(R.m2, ME, PEOPLE).claimed], ['You', true]);
  eq('analysed after a claim', f.ownCell(R.a1, ME, PEOPLE),
     { name: 'Maya Lopez', you: false, more: 1, claimed: false, none: false,
       title: 'Analysed by Maya Lopez; claimed by Jin Park' });
  eq('nobody', f.ownCell(R.s0, ME, PEOPLE),
     { name: 'Not recorded', you: false, more: 0, claimed: false, none: true,
       title: 'Who ran this wasn’t recorded: it was stored before the portal kept that.' });
  eq('nobody signed in: names only', f.ownCell(R.s2, null, PEOPLE).name, 'Alex Kim');
  eq('a name the people map lacks', f.ownCell({ by: ['sam.wu@example.com'] }, ME, PEOPLE).name, 'sam.wu');
  eq('the cell', f.ownCellHtml(R.s1, ME, PEOPLE),
     '<span class="own-who" title="Analysed by Alex Kim (latest) and Jin Park">You<span class="own-more">+1</span></span>');
  eq('a claimed cell', f.ownCellHtml(R.sc, ME, PEOPLE),
     '<span class="own-who" title="Claimed by Dana Ortiz">Dana Ortiz<span class="own-cl">· claimed</span></span>');
  eq('Not recorded\'s cell', f.ownCellHtml(R.s0, ME, PEOPLE),
     '<span class="own-who none" title="Who ran this wasn’t recorded: it was stored before the portal kept that.">Not recorded</span>');
  eq('names escaped', f.ownCellHtml({ by: ['x@e.com'] }, ME, { 'x@e.com': '<b>"Q"</b>' }),
     '<span class="own-who" title="Analysed by &lt;b&gt;&quot;Q&quot;&lt;/b&gt;">&lt;b&gt;&quot;Q&quot;&lt;/b&gt;</span>');

  // ── the list to tick ──
  const opts = f.ownOptions(RUNS, RUNS.slice(0, 6), ME, PEOPLE, new Set());
  eq('Me first, then A–Z, then Not recorded; counted under the other filters', opts,
     [{ key: ALEX, label: 'Me', name: 'Alex Kim', n: 4, me: true }, { key: DANA, label: 'Dana Ortiz', n: 2 },
      { key: PARK, label: 'Jin Park', n: 1 }, { key: MAYA, label: 'Maya Lopez', n: 0 },
      { key: '', label: 'Not recorded', n: 1, none: true }]);
  eq('someone ticked stays listed after their samples go', f.ownOptions([R.s2], [R.s2], ME, PEOPLE, new Set([DANA])).map(o => [o.label, o.n]),
     [['Me', 1], ['Dana Ortiz', 0]]);
  eq('no Not recorded where every sample has someone, unless ticked',
     [f.ownOptions([R.s2], [R.s2], ME, PEOPLE, new Set()).map(o => o.label),
      f.ownOptions([R.s2], [R.s2], ME, PEOPLE, new Set([''])).map(o => o.label)], [['Me'], ['Me', 'Not recorded']]);
  eq('nobody signed in: no Me', f.ownOptions([R.s1], [R.s1], null, PEOPLE, new Set()).map(o => o.label),
     ['Alex Kim', 'Jin Park']);
  eq('the words: anyone', f.ownText(new Set(), ME, PEOPLE), 'Anyone');
  eq('Me first, then A–Z, Not recorded last', [f.ownText(new Set([DANA, ALEX]), ME, PEOPLE),
                                               f.ownText(new Set(['', PARK]), ME, PEOPLE)],
     ['Me, Dana Ortiz', 'Jin Park, Not recorded']);
  eq('past three', f.ownText(new Set([MAYA, PARK, DANA, ALEX]), ME, PEOPLE), 'Me, Dana Ortiz and 2 more');
  const pop = f.ownPopHtml(opts, new Set([ALEX, DANA]), 'vfToggleBy', 'vfSetBy([])', 'rc');
  eq('its head counts the ticked', /<span class="vf-hint">2 of 5<\/span>/.test(pop), true);
  eq('ticked rows checked', (pop.match(/ checked/g) || []).length, 2);
  eq('a tick calls the tab\'s toggle with its key', pop.includes(`data-own="${DANA}" checked onchange="vfToggleBy(this.dataset.own)"`), true);
  eq('lines after Me and before Not recorded', (pop.match(/own-sep/g) || []).length, 2);
  eq('Me shows your name', pop.includes('Me<span class="own-me">· Alex Kim</span>'), true);
  eq('Not recorded marked', pop.includes('<label class="vf-opt own-opt none">'), true);
  eq('Clear: its key, its call, on', pop.includes('<button class="btn btn-sm" data-help="rc.by.clear" onclick="vfSetBy([])">Clear</button>'), true);
  eq('Clear is off with nobody ticked',
     f.ownPopHtml(opts, new Set(), 'vfToggleBy', 'vfSetBy([])', 'rc').includes('onclick="vfSetBy([])" disabled>'), true);
  eq('nobody ticked: everyone', f.ownPopHtml(opts, new Set(), 'x', 'y', 'rc').includes('>everyone<'), true);
  eq('a key escaped into its attribute', f.ownPopHtml([{ key: 'o\'b"x@e.com', label: 'O', n: 1 }], new Set(), 't', 'c', 'rc')
     .includes('data-own="o&#39;b&quot;x@e.com"'), true);
  eq('each tab\'s Clear, its own help', ['cmp', 'tr'].map(tab => f.ownPopHtml(opts, new Set(), 'x', 'y', tab)
     .includes(`data-help="${tab}.by.clear"`)), [true, true]);

  // ── a list filled in place: rebuilt only when its people change, so a tick keeps its scroll and its box ──
  const fp = fakePop();
  const o1 = f.ownOptions(RUNS, RUNS, ME, PEOPLE, new Set());
  f.ownFillPop(fp, o1, new Set(), 'vfToggleBy', 'vfSetBy([])', 'rc');
  eq('first: the whole list', fp.innerHTML, f.ownPopHtml(o1, new Set(), 'vfToggleBy', 'vfSetBy([])', 'rc'));
  fp.build();
  const built = fp.innerHTML, sel1 = new Set([DANA]);
  const o2 = f.ownOptions(RUNS, RUNS.slice(0, 3), ME, PEOPLE, sel1);
  f.ownFillPop(fp, o2, sel1, 'vfToggleBy', 'vfSetBy([])', 'rc');
  eq('a tick: written onto its nodes, not rebuilt', fp.innerHTML === built, true);
  eq('…its ticks', fp.rows.map(r => [r.box.dataset.own, r.box.checked, r.cls.has('on')]),
     o2.map(o => [o.key, o.key === DANA, o.key === DANA]));
  eq('…its counts', [fp.rows.map(r => r.unit.textContent), o2.map(o => String(o.n)).join() !== o1.map(o => String(o.n)).join()],
     [o2.map(o => String(o.n)), true]);
  eq('…its head and Clear', [fp.hint.textContent, fp.btn.disabled], [`1 of ${o2.length}`, false]);
  f.ownFillPop(fp, o1, new Set(), 'vfToggleBy', 'vfSetBy([])', 'rc');
  eq('cleared: everyone, Clear off, nothing ticked', [fp.innerHTML === built, fp.hint.textContent, fp.btn.disabled,
                                                     fp.rows.every(r => !r.box.checked && !r.cls.has('on'))],
     [true, 'everyone', true, true]);
  const o3 = f.ownOptions(RUNS.slice(0, 2), RUNS.slice(0, 2), ME, PEOPLE, new Set());
  f.ownFillPop(fp, o3, new Set(), 'vfToggleBy', 'vfSetBy([])', 'rc');
  eq('other people: rebuilt', fp.innerHTML, f.ownPopHtml(o3, new Set(), 'vfToggleBy', 'vfSetBy([])', 'rc'));
  const o4 = f.ownOptions([R.s3], [R.s3], ME, PEOPLE, new Set());
  f.ownFillPop(fp, o4, new Set(), 'vfToggleBy', 'vfSetBy([])', 'rc');
  fp.build();
  const maya = run('261101_GX2-B0-BOL', '2026-11-01T10:00:00Z', { by: [MAYA] });
  const o5 = f.ownOptions([maya], [maya], ME, PEOPLE, new Set());
  f.ownFillPop(fp, o5, new Set(), 'vfToggleBy', 'vfSetBy([])', 'rc');
  eq('as many people, but others: rebuilt', [o4.length === o5.length, fp.innerHTML.includes('>Maya Lopez<'),
                                             fp.innerHTML.includes('>Dana Ortiz<')], [true, true, false]);

  // ── the controls from the keyboard ──
  let opened = 0, prevented = 0;
  const kev = key => ({ key, preventDefault() { prevented++; } });
  ['Enter', ' ', 'a', 'Tab'].forEach(k => f.ownKeyOpen(kev(k), () => opened++));
  eq('Enter and Space open a list, and only they, without scrolling the page', [opened, prevented], [2, 2]);

  // ── the order ──
  const byOrder = ['261209_CT9-S2-BOL', '261208_CT9-S1-BOL', '261130_AB8-M2-BOL',    // yours, newest first
                   '261205_CT9-S3-BOL', '261203_PX5-C2-Cond', '261120_CT9-S0-Cond',  // Dana Ortiz
                   '261115_GX2-A1-BOL',                                              // Maya Lopez
                   '261124_CT9-S0-BOL', '261021_GX2-A0-BOL'];                        // Not recorded
  eq('Analysed by: yours, then A–Z, then Not recorded', names(f.ownSortRows(RUNS, 'by', ME, PEOPLE)), byOrder);
  eq('the other way: Not recorded still last', names(RUNS.slice().sort((a, b) => f.ownCompare(a, b, ME, PEOPLE, -1))),
     ['261115_GX2-A1-BOL', '261205_CT9-S3-BOL', '261203_PX5-C2-Cond', '261120_CT9-S0-Cond',
      '261209_CT9-S2-BOL', '261208_CT9-S1-BOL', '261130_AB8-M2-BOL', '261124_CT9-S0-BOL', '261021_GX2-A0-BOL']);
  eq('Sample name', names(f.ownSortRows(RUNS, 'name', ME, PEOPLE)),
     ['261021_GX2-A0-BOL', '261115_GX2-A1-BOL', '261120_CT9-S0-Cond', '261124_CT9-S0-BOL', '261130_AB8-M2-BOL',
      '261203_PX5-C2-Cond', '261205_CT9-S3-BOL', '261208_CT9-S1-BOL', '261209_CT9-S2-BOL']);
  eq('newest first: as given, and not in place', [names(f.ownSortRows(RUNS, '', ME, PEOPLE)), f.ownSortRows(RUNS, '', ME, PEOPLE) !== RUNS],
     [names(RUNS), true]);
  // A run analysed again keeps its run date: ties go by the run date Recall shows, not by when it was analysed.
  const ra = run('X1', '2026-12-09T00:00:00Z', { by: [ALEX], run_date: '2026-11-01' });
  const rb = run('X2', '2026-12-01T00:00:00Z', { by: [ALEX], run_date: '2026-12-05' });
  eq('ties: the newest run date first', [names(f.ownSortRows([ra, rb], 'by', ME, PEOPLE)),
                                        names(f.ownSortRows([ra, Object.assign({}, rb, { sample_name: 'X1' })], 'name', ME, PEOPLE)
                                              .map((r, i) => Object.assign({}, r, { sample_name: r.run_date })))],
     [['X2', 'X1'], ['2026-12-05', '2026-11-01']]);
  eq('the same name: newest first', names(f.ownSortRows([run('A', '2026-01-01T00:00:00Z'), run('A', '2026-02-01T00:00:00Z')]
                                                         .map((r, i) => Object.assign(r, { bin_id: 'b' + i })), 'name', ME, PEOPLE)
                                          .map(r => Object.assign({}, r, { sample_name: r.timestamp.slice(0, 7) }))),
     ['2026-02', '2026-01']);

  // Recall's column sort, through the page's own sortRuns and setSort.
  C.set('LK_ME', ME); C.set('_viewPeople', PEOPLE); C.set('_sortKey', 'by'); C.set('_sortDir', 1);
  eq('Recall sorts by Analysed by', names(f.sortRuns(RUNS)), byOrder);
  C.set('_sortDir', -1);
  eq('…and the other way', names(f.sortRuns(RUNS))[0], '261115_GX2-A1-BOL');
  C.set('LK_ME', null);
  eq('nobody signed in: no owner order', names(f.sortRuns(RUNS)), names(RUNS));
  C.set('_sortKey', null); C.set('_sortDir', -1);
  f.setSort('by');
  eq('the first press: yours first', [C.get('_sortKey'), C.get('_sortDir')], ['by', 1]);
  f.setSort('by');
  eq('the second: the other way', C.get('_sortDir'), -1);

  // ── Recall's controls ──
  const D = makeDoc();
  const RC = load(page, D), g = RC.out;
  ['vfClaim', 'vf-by-anchor', 'vf-by-wrap', 'vfClaimBar', 'vfByPop', 'vf-by-val', 'vfChips', 'viewRunsHost']
    .forEach(id => D.el(id));
  RC.set('LK_ME', ME); RC.set('_viewPeople', PEOPLE);
  g.vfOwnSync();
  eq('signed in: Analysed by and Claim shown', [D.els['vf-by-anchor'].style.display, D.els.vfClaim._cls.has('show')], ['', true]);
  RC.set('VF_CLAIM', true); g.vfOwnSync();
  eq('claim mode sets Analysed by aside', D.els['vf-by-wrap']._cls.has('dim'), true);
  RC.set('VF_CLAIM', false); g.vfOwnSync();
  eq('…and gives it back', D.els['vf-by-wrap']._cls.has('dim'), false);
  RC.set('LK_ME', null); g.vfOwnSync();
  eq('nobody signed in: neither', [D.els['vf-by-anchor'].style.display, D.els.vfClaim._cls.has('show')], ['none', false]);
  RC.set('LK_ME', ME);
  RC.set('VF_BY', new Set([DANA]));
  g.vfRenderBy(RUNS, RUNS.slice(0, 6));
  eq('its list', D.els.vfByPop.innerHTML,
     g.ownPopHtml(g.ownOptions(RUNS, RUNS.slice(0, 6), ME, PEOPLE, new Set([DANA])), new Set([DANA]), 'vfToggleBy',
                  'vfSetBy([])', 'rc'));
  eq('its words and tint', [D.els['vf-by-val'].textContent, D.els['vf-by-wrap']._cls.has('set')], ['Dana Ortiz', true]);
  g.vfToggleBy(ALEX);
  eq('a tick adds, and the table is drawn again', [[...RC.get('VF_BY')], RC.get('calls').slice(-1)[0]], [[DANA, ALEX], 'apply']);
  g.vfToggleBy(DANA);
  eq('…and takes away', [...RC.get('VF_BY')], [ALEX]);
  g.vfSetBy([]);
  eq('cleared', RC.get('VF_BY').size, 0);
  g.vfRenderBy(RUNS, RUNS);
  eq('untinted when nobody is ticked', [D.els['vf-by-val'].textContent, D.els['vf-by-wrap']._cls.has('set')], ['Anyone', false]);
  g.renderFilterChips({ by: 'Me, Dana Ortiz', claim: false });
  eq('its chip', D.els.vfChips.innerHTML.includes('<span class="vf-chip"><span class="k">analysed by</span>Me, Dana Ortiz'
     + '<span class="x" aria-label="Show everyone’s samples" data-help="rc.chip.by" onclick="vfSetBy([])">×</span></span>'), true);
  g.renderFilterChips({ by: 'Me', claim: true });
  eq('in claim mode: set aside, nothing to press', [D.els.vfChips.innerHTML.includes('Me · set aside while claiming'),
                                                    D.els.vfChips.innerHTML.includes('rc.chip.by')], [true, false]);
  g.renderFilterChips({ by: '' });
  eq('no chip when nobody is ticked', D.els.vfChips.innerHTML, '');

  // Recall's column, through the page's own renderViewRuns.
  RC.set('_sortKey', 'by'); RC.set('_sortDir', 1);
  g.renderViewRuns(RUNS.slice(0, 3));
  const html = D.els.viewRunsHost.innerHTML;
  ok('the column\'s heading, sortable', /<th class=" sortable sorted"\s+data-help="rc\.sort" onclick="setSort\('by'\)">Analysed by/.test(html));
  ok('after Stand', html.indexOf('<th>Stand</th>') < html.indexOf("setSort('by')")
     && html.indexOf("setSort('by')") < html.indexOf('<th>Analyses</th>'));
  eq('a cell for each row', (html.match(/<td class="by-cell">/g) || []).length, 3);
  ok('yours first', html.indexOf('261209_CT9-S2-BOL') < html.indexOf('261205_CT9-S3-BOL'));
  RC.set('__cols', ['ecsa::Average ECSA']); RC.set('VF_COLS', new Set(['ecsa::Average ECSA']));   // grouped: the band
  g.renderViewRuns(RUNS.slice(0, 1));
  ok('the group band spans the column too', D.els.viewRunsHost.innerHTML.includes('<th colspan="6"></th>'));
  RC.set('VF_CLAIM', true);
  g.renderViewRuns(RUNS.slice(0, 1));
  ok('…and the tick', D.els.viewRunsHost.innerHTML.includes('<th colspan="7"></th>'));
  RC.set('VF_CLAIM', false); RC.set('LK_ME', null); RC.set('_sortKey', null);
  g.renderViewRuns(RUNS.slice(0, 1));
  ok('nobody signed in: no column', !D.els.viewRunsHost.innerHTML.includes('by-cell')
     && D.els.viewRunsHost.innerHTML.includes('<th colspan="5"></th>'));

  // ── Comparisons' list ──
  const E = makeDoc();
  const CM = load(page, E), h = CM.out;
  ['cfw-by-anchor', 'cf-sort', 'cfw-sort', 'cfByPop', 'cfByVal', 'cfw-by'].forEach(id => E.el(id));
  CM.set('LK_ME', ME); CM.set('_viewPeople', PEOPLE);
  CM.set('CF', { stand: 'FCTS 3', step: 'b5', cond: '', has: 'none', by: new Set([PARK]), build: new Map(), sort: 'by' });
  h.cmpSyncBy(RUNS, RUNS.slice(0, 2));
  eq('shown, Analysed by offered and chosen', [E.els['cfw-by-anchor'].style.display, E.els['cf-sort']._opts.by.hidden,
                                               E.els['cf-sort'].value, E.els['cfw-sort']._cls.has('set')], ['', false, 'by', true]);
  eq('its list and words', [E.els.cfByPop.innerHTML.includes('onchange="cmpToggleBy(this.dataset.own)"'),
                            E.els.cfByPop.innerHTML.includes('data-help="cmp.by.clear" onclick="cmpSetBy([])"'),
                            E.els.cfByVal.textContent, E.els['cfw-by']._cls.has('set')], [true, true, 'Jin Park', true]);
  h.cmpClearFilter('by');
  eq('its chip\'s × clears it alone', [CM.get('CF').by.size, CM.get('CF').stand], [0, 'FCTS 3']);
  CM.get('CF').by.add(DANA);
  h.cmpClearFilters();
  eq('Clear filters clears it, not the order', [CM.get('CF').by.size, CM.get('CF').stand, CM.get('CF').sort], [0, '', 'by']);
  h.cmpToggleBy(MAYA); h.cmpToggleBy(ALEX); h.cmpToggleBy(MAYA);
  eq('ticks', [[...CM.get('CF').by], CM.get('calls').slice(-1)[0]], [[ALEX], 'pick']);
  h.cmpSetBy([]);
  eq('cleared', CM.get('CF').by.size, 0);
  CM.set('LK_ME', null);
  h.cmpSyncBy(RUNS, RUNS);
  eq('nobody signed in: hidden, and no owner order', [E.els['cfw-by-anchor'].style.display, E.els['cf-sort']._opts.by.hidden,
                                                      E.els['cf-sort'].value, h.cmpSortHow()], ['none', true, '', '']);
  CM.get('CF').sort = 'name';
  eq('…but by name', h.cmpSortHow(), 'name');

  // ── Trends' list ──
  const T = makeDoc();
  const TC = load(page, T), t = TC.out;
  ['trq', 'trStand', 'trwStand', 'trwBy-anchor', 'trSort', 'trwSort', 'trByPop', 'trByVal', 'trwBy'].forEach(id => T.el(id));
  TC.set('LK_ME', ME); TC.set('_viewPeople', PEOPLE); TC.set('_viewRuns', RUNS);
  TC.set('TR_BY', new Set([DANA])); TC.set('TR_SORT', 'name');
  eq('Dana\'s, by name', names(t.trShownRuns()), ['261120_CT9-S0-Cond', '261203_PX5-C2-Cond', '261205_CT9-S3-BOL']);
  eq('every sample for the counts', t.trShownRuns(true).length, RUNS.length);
  T.els.trStand.value = 'FCTS 2';
  eq('with the other filters', names(t.trShownRuns()), ['261205_CT9-S3-BOL']);
  T.els.trStand.value = '';
  TC.set('TR_SORT', 'by'); TC.set('TR_BY', new Set());
  eq('Analysed by\'s order', names(t.trShownRuns()), byOrder);
  t.trSyncBy(t.trShownRuns(true));
  eq('shown and chosen', [T.els['trwBy-anchor'].style.display, T.els.trSort.value, T.els.trwSort._cls.has('set'),
                          T.els.trByVal.textContent, T.els.trwBy._cls.has('set')], ['', 'by', true, 'Anyone', false]);
  t.trToggleBy(PARK);
  eq('a tick, and the chart drawn again', [[...TC.get('TR_BY')], TC.get('calls').slice(-1)[0]], [[PARK], 'trends']);
  t.trSyncBy(t.trShownRuns(true));
  eq('tinted, with its list', [T.els.trwBy._cls.has('set'), T.els.trByPop.innerHTML.includes('onchange="trToggleBy(this.dataset.own)"'),
                               T.els.trByPop.innerHTML.includes('data-help="tr.by.clear" onclick="trSetBy([])"')], [true, true, true]);
  t.trSetBy([]);
  eq('cleared', TC.get('TR_BY').size, 0);
  // Its people: those of the samples the chart in view can take.
  const withA = (r, a) => Object.assign({}, r, { Data: [{ Analysis: a }] });
  TC.set('_viewRuns', [withA(R.s3, 'ecsa'), withA(R.a1, 'eis')]); TC.set('TR_ACTIVE', 'ecsa'); TC.set('TR_BY', new Set());
  t.trSyncBy([]);
  eq('the people of the samples its chart can take', [T.els.trByPop.innerHTML.includes('>Dana Ortiz<'),
                                                     T.els.trByPop.innerHTML.includes('Maya Lopez')], [true, false]);
  TC.set('_viewRuns', RUNS); TC.set('TR_ACTIVE', null);
  TC.set('LK_ME', null); TC.set('TR_BY', new Set([DANA]));
  eq('nobody signed in: everyone, newest first', names(t.trShownRuns()), names(RUNS));
  t.trSyncBy(RUNS);
  eq('…and the control hidden', [T.els['trwBy-anchor'].style.display, T.els.trSort._opts.by.hidden, T.els.trSort.value],
     ['none', true, '']);

  // ── an owner list that would run past the window's right edge opens leftwards ──
  const P = makeDoc();
  const PC = load(page, P), q = PC.out;
  ['vfByPop', 'cfByPop', 'trByPop'].forEach(id => P.el(id));
  P.els.vfByPop._rect = { right: 1460 };
  q.vfToggleByPop();
  eq('Recall\'s opens, leftwards', [P.els.vfByPop._cls.has('show'), P.els.vfByPop._cls.has('vf-pop-right')], [true, true]);
  q.vfToggleByPop();
  P.els.vfByPop._rect = { right: 900 };
  q.vfToggleByPop();
  eq('…and rightwards where it fits', [P.els.vfByPop._cls.has('show'), P.els.vfByPop._cls.has('vf-pop-right')], [true, false]);
  P.els.cfByPop._rect = { right: 1436 }; P.els.trByPop._rect = { right: 1500 };
  q.cmpToggleByPop(); q.trToggleByPop();
  eq('Comparisons\' and Trends\' too', [P.els.cfByPop._cls.has('vf-pop-right'), P.els.trByPop._cls.has('vf-pop-right')], [true, true]);
  P.els.trByPop._rect = { right: 2000 };
  q.trToggleByPop();
  eq('closing places nothing', [P.els.trByPop._cls.has('show'), P.els.trByPop._cls.has('vf-pop-right')], [false, true]);
  q.vfToggleByPop();
  PC.set('VF_CLAIM', true);
  q.vfToggleByPop();
  eq('Recall\'s does not open while claiming (set aside)', P.els.vfByPop._cls.has('show'), false);

  // ── the claim strip's words ──
  eq('a claim of yours counts under Me', f.lkStrip(R.m2, ME, PEOPLE).text,
     'Claimed by you on 9 Dec 2026. It counts as yours in the name search and under Me in Analysed by. '
     + 'Only the admin can take a claim back.');

  // ── the page's markup ──
  eq('Only samples I analysed is gone', ['vfMine', 'VF_MINE', 'vfSetMine', 'rc.mine', 'Only samples I analysed']
     .filter(x => page.includes(x)), []);
  const at = x => page.indexOf(x);
  ok('Recall: Analysed by after Stand, before the dates',
     at('id="vf-stand-wrap"') < at('id="vf-by-wrap"') && at('id="vf-by-wrap"') < at('id="vf-dates-wrap"'));
  ok('…its list beside it', /id="vf-by-wrap" data-help="rc\.by" onclick="vfToggleByPop\(\)"[\s\S]{0,500}<div class="vf-pop" id="vfByPop"><\/div>/.test(page));
  eq('each control reached and opened from the keyboard', [['vf-by-wrap', 'vfToggleByPop'], ['cfw-by', 'cmpToggleByPop'],
     ['trwBy', 'trToggleByPop']].map(([id, fn]) => new RegExp(`id="${id}"[^>]*onclick="${fn}\\(\\)"\\s+tabindex="0" role="button" `
     + `aria-haspopup="true" onkeydown="ownKeyOpen\\(event, ${fn}\\)">`).test(page)), [true, true, true]);
  ok('a click whose button rebuilt its own list stays in it',
     page.includes("  if (ev.composedPath().some(n => n instanceof Element && n.classList.contains('vf-pop'))) return;"));
  ok('a rename alone redraws the names', page.includes('data.analysis_aliases || null, data.people || null]);'));
  ok('the custom plot counts what every other filter lists, then filters by owner',
     /if \(built\) forBy\.push\(run\);\n    if \(owned\) forBuild\.push\(run\);\n    if \(!asked\) return;/.test(page) && page.includes('  cmpSyncBy(famRuns, forBy);')
     && page.includes('built = bfPasses(run, CF.build), asked = owned && built;') && !page.includes('cmpSyncBy(famRuns, famRuns'));
  ok('…hidden until signed in', /<span class="vf-anchor" id="vf-by-anchor" style="display: none">/.test(page));
  ok('Comparisons: after Show, then Sort, before the hint',
     at('id="cfw-has"') < at('id="cfw-by"') && at('id="cfw-by"') < at('id="cfw-sort"') && at('id="cfw-sort"') < at('id="cmpPickHint"'));
  ok('Trends: after Condition, then Sort, before Add all shown',
     at('id="trwCond"') < at('id="trwBy"') && at('id="trwBy"') < at('id="trwSort"') && at('id="trwSort"') < at('data-help="tr.addall"'));
  ok('the sort choices', (page.match(/<option value="">Newest first<\/option>\s*<option value="name">Sample name<\/option>\s*<option value="by">Analysed by<\/option>/g) || []).length === 2);
  ok('a click in an owner control keeps its list open',
     /ev\.target\.closest\('#vf-by-wrap'\)[\s\S]{0,120}ev\.target\.closest\('#cfw-by'\) \|\| ev\.target\.closest\('#trwBy'\)\) return;/.test(page));
}

checks(PAGE);

// ── small breaks that the checks above must catch ───────────────────────────────────────────────────────────────────
const PAGE_MUTANTS = [
  ['claimers not owners', '  const keys = [...new Set([...lkBy(entry), ...lkClaims(entry).map(c => c.e)])];',
   '  const keys = [...new Set([...lkBy(entry)])];'],
  ['nobody not a key', "  return keys.length ? keys : [''];", '  return keys;'],
  ['nothing ticked passes nothing', '  return !sel || !sel.size || ownKeys(entry).some(k => sel.has(k));',
   '  return !!sel && ownKeys(entry).some(k => sel.has(k));'],
  ['every owner must be ticked', '  return !sel || !sel.size || ownKeys(entry).some(k => sel.has(k));',
   '  return !sel || !sel.size || ownKeys(entry).every(k => sel.has(k));'],
  ['the first analyst shown', "  const shown = by.length ? by[by.length - 1] : claims[0].e;", "  const shown = by.length ? by[0] : claims[0].e;"],
  ['you by name', "  return { name: you ? 'You' : who(shown), you,", "  return { name: who(shown), you,"],
  ['+N counting the one shown', '  return { name: you ? \'You\' : who(shown), you, more: ownKeys(entry).length - 1,',
   '  return { name: you ? \'You\' : who(shown), you, more: ownKeys(entry).length,'],
  ['an analysed sample shown as claimed', '           title: parts.join(\'; \') };', '           title: parts.join(\'; \'), claimed: !!claims.length };'],
  ['the latest not first in the title', '  if (by.length) parts.push(\'Analysed by \' + lkAnd(by.slice().reverse().map((e, i) =>',
   '  if (by.length) parts.push(\'Analysed by \' + lkAnd(by.slice().map((e, i) =>'],
  ['claimers left out of the title', "  if (claims.length) parts.push((by.length ? 'claimed by ' : 'Claimed by ') + lkAnd(claims.map(c => who(c.e))));", ''],
  ['the cell\'s title unescaped', '  return `<span class="own-who${c.none ? \' none\' : \'\'}" title="${escapeAttr(c.title)}">${escapeHtml(c.name)}`',
   '  return `<span class="own-who${c.none ? \' none\' : \'\'}" title="${c.title}">${escapeHtml(c.name)}`'],
  ['no +N', "    + (c.more ? `<span class=\"own-more\">+${c.more}</span>` : '')", ''],
  ['claims uncounted', '  (rows || []).forEach(r => ownKeys(r).forEach(k => n.set(k, (n.get(k) || 0) + 1)));',
   '  (rows || []).forEach(r => lkBy(r).forEach(k => n.set(k, (n.get(k) || 0) + 1)));'],
  ['counts over every sample', '  (rows || []).forEach(r => ownKeys(r).forEach(k => n.set(k, (n.get(k) || 0) + 1)));',
   '  (all || []).forEach(r => ownKeys(r).forEach(k => n.set(k, (n.get(k) || 0) + 1)));'],
  ['the ticked dropped from the list', '  (sel || new Set()).forEach(k => keys.add(k));', ''],
  ['people in the order met', '    .sort((a, b) => a.label.localeCompare(b.label) || a.key.localeCompare(b.key))', ''],
  ['Not recorded always listed', "  if (keys.has('')) out.push({ key: '', label: 'Not recorded'", "  if (true) out.push({ key: '', label: 'Not recorded'"],
  ['Me twice', "  [...keys].filter(k => k && (!me || k !== me.email))", '  [...keys].filter(k => k)'],
  ['the ticked in the order ticked', "  return lkSome([...sel].sort((a, b) => rank(a) - rank(b) || label(a).localeCompare(label(b))).map(label));",
   '  return lkSome([...sel].map(label));'],
  ['no "and N more"', "  return names.length > 3 ? `${names.slice(0, 2).join(', ')} and ${names.length - 2} more` : names.join(', ');",
   "  return names.join(', ');"],
  ['Clear always on', "    + `${sel.size ? '' : ' disabled'}>Clear</button><span class=\"spacer\"></span>`", "    + `>Clear</button><span class=\"spacer\"></span>`"],
  ['ticks not shown', "      + `<input type=\"checkbox\" data-own=\"${escapeAttr(o.key)}\"${on ? ' checked' : ''} onchange=\"${toggle}(this.dataset.own)\">`",
   "      + `<input type=\"checkbox\" data-own=\"${escapeAttr(o.key)}\" onchange=\"${toggle}(this.dataset.own)\">`"],
  ['Not recorded first', '  if (x.none !== y.none) return x.none ? 1 : -1;', '  if (x.none !== y.none) return x.none ? -1 : 1;'],
  ['Not recorded turned around too', '  if (x.none !== y.none) return x.none ? 1 : -1;', '  if (x.none !== y.none) return (x.none ? 1 : -1) * dir;'],
  ['yours not first', "  const c = ((y.you ? 1 : 0) - (x.you ? 1 : 0)) || x.name.localeCompare(y.name);",
   '  const c = x.name.localeCompare(y.name);'],
  ['ties oldest first', "  return c ? c * (dir < 0 ? -1 : 1) : ownWhen(b).localeCompare(ownWhen(a));",
   "  return c ? c * (dir < 0 ? -1 : 1) : ownWhen(a).localeCompare(ownWhen(b));"],
  ['ties by when analysed', "const ownWhen = r => String(r.run_date || r.timestamp || '');", "const ownWhen = r => String(r.timestamp || '');"],
  ['a list rebuilt on every tick', '  if (!body || pop.dataset.own !== sig) {', '  if (true) {'],
  ['the people not its signature', "  const sig = opts.map(o => o.key).join('\\n');", '  const sig = String(opts.length);'],
  ['ticks not written', "    row.classList.toggle('on', on);\n    if (box.checked !== on) box.checked = on;", "    row.classList.toggle('on', on);"],
  ['a ticked row not marked', "    row.classList.toggle('on', on);\n    if (box.checked !== on) box.checked = on;", '    if (box.checked !== on) box.checked = on;'],
  ['counts not written', "    row.querySelector('.vf-unit').textContent = String(n.get(box.dataset.own) || 0);", ''],
  ['the head not written', "  pop.querySelector('.vf-pophead .vf-hint').textContent = ticked ? `${ticked} of ${opts.length}` : 'everyone';", ''],
  ['Clear not switched', "'everyone';\n  pop.querySelector('.vf-popfoot button').disabled = !sel.size;", "'everyone';"],
  ['the signature not kept', '    pop.dataset.own = sig;\n', ''],
  ['Space does not open', "  if (ev.key !== 'Enter' && ev.key !== ' ') return;", "  if (ev.key !== 'Enter') return;"],
  ['the key scrolls the page', '  ev.preventDefault();\n  open();', '  open();'],
  ['opened while claiming', '  if (VF_CLAIM) return;               // set aside while claiming\n', ''],
  ['Trends lists everyone', "  const all = (_viewRuns || []).filter(r => !a || (r.Data || []).some(d => String(d.Analysis || '') === a));",
   '  const all = _viewRuns || [];'],
  ['a Clear help key for one tab only', "data-help=\"${{ rc: 'rc.by.clear', cmp: 'cmp.by.clear', tr: 'tr.by.clear' }[tab]}\"",
   'data-help="rc.by.clear"'],
  ['Recall\'s control not reachable from the keyboard',
   'tabindex="0" role="button" aria-haspopup="true" onkeydown="ownKeyOpen(event, vfToggleByPop)"', ''],
  ['a rebuilt list closes on its own click',
   "  if (ev.composedPath().some(n => n instanceof Element && n.classList.contains('vf-pop'))) return;\n", ''],
  ['a rename not redrawn', 'data.analysis_aliases || null, data.people || null]);', 'data.analysis_aliases || null]);'],
  ['the custom plot counts its owner filter too', '    if (built) forBy.push(run);', '    if (asked) forBy.push(run);'],
  ['a name sort Z–A', "  if (how === 'name') list.sort((a, b) => String(a.sample_name || '').localeCompare(String(b.sample_name || ''))",
   "  if (how === 'name') list.sort((a, b) => String(b.sample_name || '').localeCompare(String(a.sample_name || ''))"],
  ['the list sorted in place', '  const list = (rows || []).slice();', '  const list = rows || [];'],
  ['Recall\'s column sort lost', "    if (_sortKey === 'by') return LK_ME ? ownCompare(a, b, LK_ME, _viewPeople, _sortDir) : 0;", ''],
  ['Recall sorts by owner signed out', "    if (_sortKey === 'by') return LK_ME ? ownCompare(a, b, LK_ME, _viewPeople, _sortDir) : 0;",
   "    if (_sortKey === 'by') return ownCompare(a, b, LK_ME, _viewPeople, _sortDir);"],
  ['the first press the other way', "  if (key === 'sample' || key === 'by') _sortDir = 1;", "  if (key === 'sample') _sortDir = 1;"],
  ['Analysed by shown signed out', "  if (by) by.style.display = LK_ME ? '' : 'none';", "  if (by) by.style.display = '';"],
  ['claim mode keeps the filter', "  if (byWrap) byWrap.classList.toggle('dim', VF_CLAIM);", ''],
  ['Claim shown signed out', "  if (claim) claim.classList.toggle('show', !!LK_ME);", "  if (claim) claim.classList.add('show');"],
  ['the control untinted', "  if (wrap) wrap.classList.toggle('set', VF_BY.size > 0);", ''],
  ['a tick redraws nothing', "  VF_BY.has(key) ? VF_BY.delete(key) : VF_BY.add(key);\n  applyViewFilters();",
   "  VF_BY.has(key) ? VF_BY.delete(key) : VF_BY.add(key);"],
  ['no chip', '  if (active.by) chips.push(active.claim', '  if (false) chips.push(active.claim'],
  ['a chip to press in claim mode', '  if (active.by) chips.push(active.claim', '  if (active.by) chips.push(false'],
  ['the column always', '  const owners = !!LK_ME;', '  const owners = true;'],
  ['the band one short', "      <th colspan=\"${(VF_CLAIM ? 6 : 5) + (owners ? 1 : 0)}\"></th>", "      <th colspan=\"${VF_CLAIM ? 6 : 5}\"></th>"],
  ['no cell', "      ${owners ? `<td class=\"by-cell\">${ownCellHtml(r, LK_ME, _viewPeople)}</td>` : ''}", ''],
  ['Comparisons\' list shown signed out', "  if (anchor) anchor.style.display = LK_ME ? '' : 'none';\n  const sort = document.getElementById('cf-sort');",
   "  if (anchor) anchor.style.display = '';\n  const sort = document.getElementById('cf-sort');"],
  ['Comparisons offers Analysed by signed out', "    if (opt) opt.hidden = !LK_ME;\n    sort.value = cmpSortHow();",
   "    if (opt) opt.hidden = false;\n    sort.value = cmpSortHow();"],
  ['Comparisons sorts by owner signed out', "function cmpSortHow() { return LK_ME || CF.sort !== 'by' ? CF.sort : ''; }",
   'function cmpSortHow() { return CF.sort; }'],
  ['Clear filters drops the order', "  CF = { stand: '', step: '', cond: '', has: '', by: new Set(), build: new Map(), sort: CF.sort };",
   "  CF = { stand: '', step: '', cond: '', has: '', by: new Set(), build: new Map(), sort: '' };"],
  ['Clear filters keeps Analysed by', "  CF = { stand: '', step: '', cond: '', has: '', by: new Set(), build: new Map(), sort: CF.sort };",
   "  CF = { stand: '', step: '', cond: '', has: '', by: CF.by, build: new Map(), sort: CF.sort };"],
  ['the chip\'s × clears nothing', "  else if (w === 'by') CF.by = new Set();", ''],
  ['Trends ignores Analysed by', '    if (!skipBy && LK_ME && !ownPasses(r, TR_BY)) return false;', ''],
  ['Trends filters for the counts too', '    if (!skipBy && LK_ME && !ownPasses(r, TR_BY)) return false;',
   '    if (LK_ME && !ownPasses(r, TR_BY)) return false;'],
  ['Trends unsorted', "  }), LK_ME || TR_SORT !== 'by' ? TR_SORT : '', LK_ME, _viewPeople);", "  }), '', LK_ME, _viewPeople);"],
  ['Trends\' control shown signed out', "  if (anchor) anchor.style.display = LK_ME ? '' : 'none';\n  const sort = document.getElementById('trSort');",
   "  if (anchor) anchor.style.display = '';\n  const sort = document.getElementById('trSort');"],
  ['Trends untinted', "  if (wrap) wrap.classList.toggle('set', TR_BY.size > 0);", ''],
  ['the strip\'s old words', "'the name search and under Me in Analysed by. Only the admin can take a claim back.' };",
   "'the name search and in Only samples I analysed. Only the admin can take a claim back.' };"],
  ['a list runs off the window', "  if (el.getBoundingClientRect().right > window.innerWidth - 8) el.classList.add('vf-pop-right');", ''],
  ['once leftwards, always', "  el.classList.remove('vf-pop-right');\n  if (el.getBoundingClientRect()", "  if (el.getBoundingClientRect()"],
  ['Recall\'s list not placed', "  vfTogglePop('vfByPop');\n  ownPlacePop(document.getElementById('vfByPop'));", "  vfTogglePop('vfByPop');"],
  ['Comparisons\' list not placed', "  el.classList.toggle('show');\n  ownPlacePop(el);\n}\nfunction cmpToggleBy(", "  el.classList.toggle('show');\n}\nfunction cmpToggleBy("],
  ['Trends\' list not placed', "  el.classList.toggle('show');\n  ownPlacePop(el);\n}\nfunction trToggleBy(", "  el.classList.toggle('show');\n}\nfunction trToggleBy("],
  ['an owner control closes its own list', "      || ev.target.closest('#cfw-by') || ev.target.closest('#trwBy')) return;",
   ") return;"],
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
