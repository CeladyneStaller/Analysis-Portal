/* Offline harness for the cell build as it stands on the page (app/templates/index.html; December 2026): the Analysis
   form's section and Admin › Cell build drawn on a small fake page (page_dom.js) by the page's own functions, and used.
     - The section: folded, opened by Change, or the cathode's loading alone where a run uses one the store doesn't have
       (sbSync), and what a run then sends.
     - The table that follows the store (sbFollow): an Admin edit, another's run or one's own, stored while Change or a
       fill has a build in it; also after Undo, in Multi-Sample's rows, and once Run has read the store.
     - The tab: the list and its filter, the table for one sample and several, a number half typed, what lets go of what
       was typed, the focus and the scroll.
   Then small breaks of them that these checks must catch. What the functions say and send is in test_page_build.js and
   test_page_admin_build.js. Every name and number is invented.

   Run:  node scripts/helpers/test_page_build_form.js */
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

const CONSTS = ['SB_FORM', 'SB_ADMIN', 'SB_ROWS', 'SB_SIDES', 'SB_GAS', 'SB_BARE', 'SB_ICON_PEN', 'LK_ICON_UNDO', 'LK_NEVER', 'LK_MONTHS', 'ADM_CB_FAMS',
                'ADM_CB_WAIT_MS', 'ADM_CB_FOOT', 'admPicked', 'admPlural'];
const FNS = ['sbKey', 'sbBuildFields', 'sbEntered', 'sbLoadingEntered', 'sbEnteredIn', 'sbBare', 'sbText', 'sbUnits', 'sbFieldName', 'sbStoredOf', 'sbFromText', 'sbSummaryLines',
             'sbSendParams', 'sbRecorded', 'sbKeptOf', 'sbWithoutLoading', 'sbLoadingText', 'sbSharedSplit', 'sbSharedText', 'sbSuggestWrap', 'sbTableHtml', 'sbFirstLayer', 'sbCellHtml',
             'sbTextHtml', 'sbCurrent', 'sbOpenFor', 'sbRowOpen', 'sbDrawSides', 'sbReset', 'sbSnapshot', 'sbFormTexts', 'sbPutAs', 'sbPutSent', 'sbPutOver', 'sbRunOver', 'sbGiveBack', 'sbFilling', 'sbSame', 'sbStoredNow', 'sbFollowed', 'sbFollow', 'sbInSight', 'sbToSend', 'sbSync',
             'sbHtml', 'sbTexts', 'sbTold', 'sbPutText', 'sbSetValues', 'sbChange', 'sbKeep', 'sbSetLayer', 'sbTouched', 'renderParams', 'paramFieldHtml', 'collectParams',
             'lkFormFields', 'lkFamilyOfScript', 'lkScript', 'lkFieldWords', 'lkValueText', 'lkDate', 'lkAnd', 'lkFieldEl', 'lkCurrent', 'lkFillPlan', 'lkFill', 'lkFillMode',
             'lkSetName', 'lkUndo', 'lkMark', 'lkUnmarkOne', 'lkUnmark', 'runKey', 'escapeHtml', 'escapeAttr',
             'admPickInit', 'admPickRender', 'admPickShown', 'admPickAgain', 'admPickToggle', 'admPickStand', 'admPickAll', 'admStandMatch',
             'admPaneBuild', 'admCbFamily', 'admCbForm', 'admCbText', 'admCbStored', 'admCbBase', 'admCbUnchanged', 'admCbChanges', 'admCbValue', 'admCbShown', 'admCbBrief',
             'admCbRows', 'admCbPicked', 'admCbTicked', 'admCbFill', 'admCbMark', 'admCbEmptied', 'admCbEmptyHtml', 'admCbEmpty', 'admCbTyped', 'admCbLayer', 'admCbName',
             'admCbPreview', 'admCbAsk', 'admCbLoneText'];

// ── the forms, as /api/scripts gives them (scripts._sample, _build_fields) ──
const text = (key, label) => ({ key, label, type: 'text', default: '', group: 'build' });
const layer = (key, label, ls, def) => ({ key, label, type: 'select', default: def || ls[0], group: 'build', options: ls.map(x => ({ value: x, label: x })) });
const form = (anode, metal, loading) => [
  { key: 'sample_name', label: 'Sample Name', type: 'text', default: '', group: 'sample' },
  { key: 'geo_area', label: 'Geometric Area (cm²)', type: 'number', default: 5, group: 'sample' },
  text('membrane', 'Base Membrane'), text('membrane_lot', 'Base Membrane Lot'),
  layer('anode_layer', 'Anode Layer', anode), text('anode_type', 'Anode Type'), text('anode_lot', 'Anode Lot'), text('anode_tape', 'Anode Catalyst Tape'),
  text('anode_tape_lot', 'Anode Catalyst Tape Lot'), { key: 'anode_loading', label: `Anode Catalyst Loading (mg ${metal}/cm²)`, type: 'number', default: '', group: 'build' },
  layer('cathode_layer', 'Cathode Layer', ['GDL', 'GDE'], 'GDE'), text('cathode_type', 'Cathode Type'), text('cathode_lot', 'Cathode Lot'),
  text('cathode_tape', 'Cathode Catalyst Tape'), text('cathode_tape_lot', 'Cathode Catalyst Tape Lot'),
  { key: 'loading', label: 'Cathode Catalyst Loading (mg Pt/cm²)', type: 'number', default: loading, group: 'build' },
  { key: 'eis_ref', label: 'Reference', type: 'number', default: 1 }];
const DEFS = { 'FC Durability': { params: form(['GDL', 'GDE'], 'Pt', 0.4) }, 'Electrolyzer Pol Curve': { params: form(['PTL', 'PTE'], 'Ir', '') } };

const B2 = { membrane: 'BM-15R', membrane_lot: 'ML-04', anode_layer: 'GDL', anode_type: 'GDL-C230', anode_lot: 'GL-12', anode_tape: 'CT-03', anode_tape_lot: 'CTL-07',
             anode_loading: 0.1, cathode_layer: 'GDE', cathode_type: 'GDE-P40', cathode_lot: 'GE-03', loading: 0.3 };
const B1 = Object.assign({}, B2, { membrane_lot: 'ML-02', cathode_layer: 'GDL', cathode_type: 'GDL-C230', cathode_lot: 'GL-11', loading: 0.4 });
const OLD = { membrane: 'BM-12' };                                    // a build Admin gave a sample whose loading nothing says
const EL = { membrane: 'BM-50E', anode_layer: 'PTL', anode_type: 'PTL-T250', cathode_layer: 'GDE', cathode_type: 'GDE-P40' };
const S1 = '261215_BX7-S1', S2 = '261218_BX7-S2', S4 = '260901_BX1-S4', S5 = '261210_BX6-S5', E1 = '261216_EL5-A1', NEW = '261221_BX7-S9';
const entry = (name, values, more) => Object.assign({ bin_id: 'K' + name.slice(-2), sample_name: name, timestamp: '2026-12-18T10:00:00Z', stand: 'FCTS 2', run_date: '2026-12-18' },
  values ? { build: { at: '2026-12-18T10:00:00Z', script: 'FC Durability', values } } : {}, more || {});
const RUNS = (more) => Object.entries(Object.assign({ [S1]: B1, [S2]: B2, [S4]: OLD, [S5]: null }, more || {})).map(([n, v]) => entry(n, v))
  .concat([entry(E1, EL, { build: { at: '2026-12-16T10:00:00Z', script: 'Electrolyzer Pol Curve', values: EL } })]);
const edited = (values, change) => { const v = Object.assign({}, values, change); Object.keys(v).forEach(k => { if (v[k] === null) delete v[k]; }); return v; };

let SOURCE = [null, ''];                                              // the page's functions, taken from it once
function load(page) {
  if (SOURCE[0] !== page) SOURCE = [page, CONSTS.map(n => constSrc(page, n)).join('\n') + '\n' + FNS.map(n => fnSrc(page, n)).join('\n')];
  const doc = { activeElement: null, scrolled: [] };
  const E = (tag, attrs, kids) => { const e = new El(doc, tag, attrs); (kids || []).forEach(k => e.appendChild(k)); return e; };
  doc.root = E('html'); doc.body = E('body'); doc.root.appendChild(doc.body);
  doc.createElement = t => new El(doc, t);
  doc.getElementById = id => doc.root.querySelector('#' + id);
  doc.querySelector = s => doc.root.querySelector(s);
  doc.querySelectorAll = s => doc.root.querySelectorAll(s);
  const sel = E('select', { id: 'sel' });
  sel.value = 'FC Durability';
  [sel, E('div', { id: 'params-container' }), E('div', { id: 'admBody' }), E('button', { id: 'admApply' }), E('span', { id: 'admFoot' })].forEach(e => doc.body.appendChild(e));
  const src = 'function esc(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }\n'
    + SOURCE[1] + `
    var scriptDefs = this.defs, _viewRuns = [], _viewBegan = 1, _viewLoaded = true, _viewPeople = {}, uploadMode = 'files', samples = [], allMatched = true, editingSampleIdx = 0, submitting = false;
    var SB_OPEN = { name: null }, SB_LOADED = '', SB_PUT = null, SB_TOUCHED = new Set(), SB_FILLING = null, SB_RUN = null, SB_SENT = {}, SB_LIST = null, SB_BEFORE = null;
    var LK_FILL = null, LK_NOTICE = '', LK_ME = null, sampleNameReplaceable = false, LOG = [], CLOCK = 1;
    function viewTick() { return ++CLOCK; }
    var ADM_SAMPLES = [], ADM_PICKS = {}, ADM_PANE = 8, ADM_STATE = {}, ADM_CB = { fam: 'fc', q: '', has: '' }, ADM_CB_WANT = null, ANSWER = null, TIMERS = [];
    const cssEscape = s => s, scriptDisplayName = s => s, lkSampleFams = () => ['fc'], lkOwnNames = (b, t) => ({ own: b || '', also: '' });
    function lkRuns() { LOG.push('read'); return Promise.resolve(_viewRuns); }
    function wireSampleNameField() {} function checkStandMismatch() {} function sbWire() {} function sbWireInput() {} function validateAllSampleNames() {}
    function renderFillBox() {} function admCbLoading() {}
    function setTimeout(fn) { TIMERS.push(fn); return TIMERS.length; } function clearTimeout(n) { TIMERS[n - 1] = null; }
    async function adminPost(p, body) { return JSON.parse(JSON.stringify(typeof ANSWER === 'function' ? ANSWER(body) : ANSWER)); }
    this.out = { ${FNS.join(', ')}, SB_ADMIN, log: () => LOG, tick: () => ++CLOCK,
      get: () => ({ open: SB_OPEN, loaded: SB_LOADED, put: SB_PUT, runs: _viewRuns, fill: LK_FILL, st: ADM_STATE.cb, rows: samples, cb: ADM_CB, touched: [...SB_TOUCHED], filling: SB_FILLING }),
      set: o => { if ('runs' in o) { _viewRuns = o.runs; _viewBegan = o.began || ++CLOCK; } if ('read' in o) _viewLoaded = o.read; if ('put' in o) SB_PUT = o.put; if ('sent' in o) SB_SENT[o.sent[0]] = o.sent[1]; if ('touched' in o) SB_TOUCHED = new Set(o.touched); if ('mode' in o) uploadMode = o.mode; if ('rows' in o) samples = o.rows; if ('shared' in o) allMatched = o.shared;
                  if ('at' in o) editingSampleIdx = o.at; if ('going' in o) { submitting = o.going !== null; SB_RUN = o.going; } if ('before' in o) SB_BEFORE = o.before; if ('samples' in o) ADM_SAMPLES = o.samples; if ('want' in o) ADM_CB_WANT = o.want; if ('cb' in o) ADM_CB = o.cb; if ('answer' in o) ANSWER = o.answer; },
      timers: () => { const t = TIMERS; TIMERS = []; t.forEach(f => f && f()); } };`;
  const ctx = { defs: DEFS, document: doc };
  vm.runInNewContext(src, ctx);
  const G = ctx.out;
  G.doc = doc;
  G.el = id => doc.getElementById(id);
  G.put = (key, v) => { G.el('param-' + key).value = v; };
  G.has = key => G.el('param-' + key).value;
  // An event at an element, heard by it and what it stands in.
  G.fire = (el, type) => { for (let n = el; n; n = n.parentElement) if (n.on && n.on[type]) n.on[type]({ type, target: el }); };
  G.settle = () => new Promise(r => setImmediate(r));
  return G;
}

const plain = el => el.textContent.replace(/\s+/g, ' ').trim();

async function checks(page) {
  let G = load(page);
  const FC = DEFS['FC Durability'].params;
  const name = v => { G.put('sample_name', v); G.sbSync(); };
  const start = (more, script) => { G = load(page); if (script) G.el('sel').value = script; G.set({ runs: RUNS(more) }); G.renderParams(); };
  // What the section shows: the folded lines, how much of the table, the note.
  const look = () => {
    const fold = G.el('sb-fold'), body = G.el('sb-body'), note = G.el('sb-note');
    return [fold.hidden ? null : fold.querySelectorAll('.lk-line').map(l => l.children.map(plain).join(': ')).slice(-1)[0],
            body.hidden ? 'folded' : body.classList.contains('sb-loading-only') ? 'loading' : 'whole', note.hidden ? '' : note.textContent];
  };
  // Run, as its handler goes about it: what the store then holds is read (`fresh`), the table shows what is taken of it, and
  // goes by what was sent. Returns what is.
  let sent = 0;
  const run = (fresh) => {
    const n = G.has('sample_name'), fields = G.lkFormFields(G.lkScript()), open = G.sbOpenFor(n), now = fresh || G.get().runs;
    const r = G.sbToSend([{ name: n, params: G.collectParams(), open, put: G.get().put, filling: G.get().filling === n }], fields, G.get().runs, { runs: now, at: G.tick() }, false)[0];
    if (r.open) {
      if (fresh) G.set({ put: G.sbFollow(G.get().put, fresh, G.tick(), G.sbFormTexts(), G.sbPutText, G.sbInSight(fields)) });
      const it = { name: n, script: G.lkScript(), texts: r.build };
      const was = G.sbStoredNow(n, now);
      G.set({ put: G.sbPutSent(G.get().put, it, was && G.sbTold(was.values, fields)), sent: ['job' + ++sent, it] });
    }
    return r.params;
  };
  const sends = run;
  // …and once it is over: stored, or not. `back`: how many runs ago it was sent.
  const over = (stored, back) => G.sbRunOver('job' + (sent - (back || 0)), stored);

  // ── the section ──
  start();
  eq('no sample named: the whole table', look(), [null, 'whole', '']);
  name(S2);
  eq('one stored with its loading: folded, table and all', look(), ['Cathode: GDE GDE-P40 · lot GE-03 · 0.3 mg Pt/cm²', 'folded', '']);
  G.put('loading', '0.11');
  eq('…so its run uses the one stored, not what the box was left at', [sends().loading, sends().membrane], ['0.3', '']);
  name(S4);
  eq('one stored with none: folded, but for the loading its run uses', look(), ['Loading: None stored, so this run uses the one below', 'loading', '']);
  G.put('loading', '0.25');
  eq('…which it does', [sends().loading, sends().membrane], ['0.25', '']);
  G.sbChange();
  eq('Change opens the whole table, the loading as it was', [look(), G.has('membrane'), G.has('loading')], [[null, 'whole', ''], 'BM-12', '0.25']);
  G.sbKeep();
  eq('…and Keep as stored folds it again', look()[1], 'loading');
  name(NEW);
  eq('a new sample: the whole table', look(), [null, 'whole', '']);
  start({}, 'Electrolyzer Pol Curve');
  name(E1);
  eq('an electrolyzer\'s loading is its build\'s: folded whole, with none stored too', look(), ['Cathode: GDE GDE-P40', 'folded', '']);

  // ── a sample stored while its table is being filled in ──
  start();
  name(NEW);
  G.put('membrane', 'BM-7'); G.sbTouched('membrane');
  G.set({ runs: RUNS({ [NEW]: B1 }) }); G.sbSync();
  eq('a new sample stored while its build is being typed: the table stays, with what was typed', [look(), G.has('membrane')], [[null, 'whole', ''], 'BM-7']);
  eq('…and its run sends that, as entered: the rest of the stored build is left as it is', (r => [r.membrane, r.anode_type, 'anode_layer' in r, r.loading])(sends()), ['BM-7', '', false, '0.4']);
  G.sbKeep();
  eq('…Keep as stored folds it', [look()[1], sends().membrane], ['folded', '']);
  G.sbSync();
  eq('…and folded it stays', look()[1], 'folded');
  start(); name(NEW); G.put('membrane', 'BM-7'); G.sbTouched('membrane'); G.set({ runs: RUNS({ [NEW]: B1 }) }); G.sbSync();
  name(S2);
  eq('…or another stored sample named: folded', look()[1], 'folded');
  start(); name(NEW); G.set({ runs: RUNS({ [NEW]: B1 }) }); G.sbSync();
  eq('nothing typed in it: folded as it is stored', look()[1], 'folded');
  start(); name(NEW); G.el('param-anode_lot').focus(); G.set({ runs: RUNS({ [NEW]: B1 }) }); G.sbSync();
  eq('…but not while a box of it has the focus', [look()[1], G.doc.activeElement === G.el('param-anode_lot')], ['whole', true]);
  G.el('sel').focus(); G.sbSync();
  eq('…folded once it hasn\'t', look()[1], 'folded');
  start(); G.put('membrane', 'BM-7'); G.sbTouched('membrane'); name(S2);
  eq('typed before a stored sample is named: folded, kept as stored', [look()[1], sends().membrane], ['folded', '']);
  // …the store not read yet as it is named: the table stands open till it is, and what is in it is nobody's still.
  const unread = (use, n) => { start(); G.set({ runs: [], read: false }); if (use) use(); name(n || S2); return look()[1]; };
  const read = (more) => { G.set({ runs: RUNS(more), read: true }); G.sbSync(); return look()[1]; };
  const typed = () => { G.put('loading', '0.35'); G.sbTouched('loading'); };
  eq('…nor any the less with the store read only then', [unread(typed), read(), sends().loading], ['whole', 'folded', '0.3']);
  eq('…or the box still in use, as files are dropped', [unread(() => G.el('param-loading').focus()), read()], ['whole', 'folded']);
  eq('…or a layer chosen first', [unread(() => G.sbSetLayer('cathode', 'GDL')), read()], ['whole', 'folded']);
  eq('…or typed since it was named', [unread(), typed(), read()], ['whole', undefined, 'folded']);
  eq('a new sample named so: its table is being filled in once the store was read without it', [unread(typed, NEW), read(), read({ [NEW]: B1 }), sends().loading], ['whole', 'whole', 'whole', '0.35']);
  start(); name(NEW); typed(); G.set({ read: false }); G.sbSync();
  eq('…and as it is read again', [look()[1], read({ [NEW]: B1 })], ['whole', 'whole']);
  name('261221_BX7-S10'); G.set({ read: false }); name(S5);
  eq('…but not the sample named next', read({ [S5]: B1 }), 'folded');
  start(); G.set({ mode: 'multi', shared: false, at: 0, rows: [{ sampleName: NEW, params: {} }] }); G.sbSync(); G.sbTouched('membrane'); G.set({ runs: RUNS({ [NEW]: B1 }) }); G.sbSync();
  const row = look()[1];
  G.renderParams();
  eq('a Multi-Sample row too, until another script\'s form', [row, look()[1]], ['whole', 'folded']);
  start(); name(NEW); typed(); G.renderParams(); name(NEW);
  eq('typed on another script\'s form, which this one has nothing of: folded as it is stored', [G.has('loading'), read({ [NEW]: B1 })], ['0.4', 'folded']);

  // ── a new sample's run that isn't stored ──
  const gone = (more) => { start(); name(NEW); Object.entries(Object.assign({ membrane: 'BM-7', anode_type: 'GDL-7', anode_tape: 'CT-7' }, more)).forEach(([k, v]) => G.put(k, v)); const r = G.sbToSend([{ name: NEW, params: G.collectParams(), open: false }], G.lkFormFields(G.lkScript()), G.get().runs, null, false)[0];
    G.set({ touched: [] }); G.sbReset(); G.sbSync(); return { name: NEW, script: G.lkScript(), texts: r.build }; };
  const given = () => ['membrane', 'anode_type', 'anode_tape', 'cathode_type'].map(k => G.has(k));
  let went = gone();
  eq('a new sample\'s run gone: its table empty for the next', given(), ['', '', '', '']);
  G.sbGiveBack(went);
  eq('…and not stored: what was entered is back', [given(), G.get().loaded], [['BM-7', 'GDL-7', 'CT-7', ''], NEW]);
  name('261221_BX7-S10');
  eq('…which another sample named doesn\'t get', given(), ['', '', '', '']);
  went = gone(); G.put('cathode_type', 'GDE-NEXT'); G.sbTouched('cathode_type'); G.sbGiveBack(went);
  eq('…nor a table something was entered in since', given(), ['', '', '', 'GDE-NEXT']);
  went = gone(); name('261221_BX7-S10'); G.sbGiveBack(went);
  eq('…nor one that is another sample\'s by then', given(), ['', '', '', '']);
  went = gone(); G.sbSetLayer('anode', 'GDE'); G.sbGiveBack(went);
  eq('…nor one whose layer was chosen since', [given(), G.has('anode_layer')], [['', '', '', ''], 'GDE']);
  went = gone(); G.set({ runs: RUNS({ [NEW]: B1 }) }); G.sbSync(); G.sbGiveBack(went);
  eq('…nor a sample stored since', [given(), look()[1]], [['', '', '', ''], 'folded']);
  went = gone(); G.el('sel').value = 'Electrolyzer Pol Curve'; G.renderParams(); name(NEW); G.sbGiveBack(went);
  eq('…nor another form', given(), ['', '', '', '']);
  went = gone({ membrane: '', anode_type: '', anode_tape: '' }); G.sbGiveBack(went);
  eq('one sent blank has nothing to give back', G.get().loaded, '');
  G.sbGiveBack(undefined);

  // ── Multi-Sample, the settings shared ──
  start();
  const batch = (names, shared) => { G.set({ mode: 'multi', rows: names.map(n => ({ sampleName: n, params: {} })), shared: shared !== false }); G.sbSync(); };
  const STORED = 'Every sample in this upload is stored and keeps its build. To change one, untick “All samples use same parameters?” and choose Change on it.';
  batch([S2, S1]);
  eq('all stored, each with a loading: folded', look(), [null, 'folded', STORED]);
  batch([S2, S5]);
  eq('one with none stored: the loading its run uses stays in sight', look(), [null, 'loading', `${STORED} ${S5} has no loading in a stored build, so its run uses the one below.`]);
  batch([S5, S4, S2]);
  eq('…two', look()[2], `${STORED} ${S5} and ${S4} have no loading in a stored build, so their runs use the one below.`);
  batch([NEW, S5]);
  eq('…beside a new sample, whose build the table is', look(), [null, 'whole', `Goes to ${NEW}, the one new sample in this upload. ${S5} is stored and keeps its build. ${S5} has no loading in a stored build, so its run uses the one below.`]);
  batch([NEW]);
  eq('all new: the table, and nothing to say', look(), [null, 'whole', '']);
  eq('more than three are counted; an electrolyzer form has none', [G.sbLoadingText(['a', 'b', 'c', 'd']), G.sbWithoutLoading([S5], RUNS(), DEFS['Electrolyzer Pol Curve'].params), G.sbLoadingText([])],
     ['4 of them have no loading in a stored build, so their runs use the one below.', [], '']);

  // ── the table follows the store ──
  const STAMP = change => ({ [S2]: edited(B2, change) });
  start();
  name(S2);
  G.sbChange();
  eq('Change reads the store again behind it', G.log(), ['read']);
  G.put('anode_lot', 'GL-99');
  G.lkUnmarkOne(G.el('param-anode_lot'));
  G.put('cathode_lot', '');
  G.set({ runs: RUNS(STAMP({ membrane_lot: 'ML-05', anode_lot: 'GL-13', cathode_lot: 'GE-04', anode_layer: 'GDE', anode_tape: null, anode_tape_lot: null, anode_loading: 0.2 })) });
  G.sbSync();
  eq('stored otherwise since, by Admin or another\'s run: the table takes it, but for what was changed by hand',
     ['membrane', 'membrane_lot', 'anode_layer', 'anode_type', 'anode_lot', 'anode_tape', 'anode_loading', 'cathode_lot'].map(k => G.has(k)),
     ['BM-15R', 'ML-05', 'GDE', 'GDL-C230', 'GL-99', '', '0.2', '']);
  eq('…still open, drawn for its layer, marked filled but for the ones typed', [look()[1], G.el('param-anode_tape').closest('.sb-cell').hidden, ['membrane_lot', 'anode_lot', 'anode_tape'].map(k => G.el('param-' + k).classList.contains('lk-filled'))],
     ['whole', true, [true, false, false]]);
  eq('…so its run records nothing it replaced', [sends().membrane_lot, sends().anode_lot], ['ML-05', 'GL-99']);
  G.set({ runs: RUNS(STAMP({ membrane_lot: 'ML-06', anode_lot: 'GL-99', cathode_lot: 'GE-04' })) });
  G.sbSync();
  eq('again: once a lot stored is the one typed, it is as stored', [G.has('membrane_lot'), G.has('anode_layer'), G.has('anode_tape'), G.has('anode_lot')], ['ML-06', 'GDL', 'CT-03', 'GL-99']);
  G.put('membrane_lot', 'ML-07');
  run();
  G.put('membrane_lot', 'ML-08');
  G.set({ runs: RUNS(STAMP({ membrane_lot: 'ML-07', anode_lot: 'GL-99', cathode_lot: null })) });
  G.sbSync();
  eq('one\'s own run stored: what was typed since for the next stays', [G.has('membrane_lot'), G.has('cathode_lot')], ['ML-08', '']);
  // A mistake that was sent, then put right: in the table, or in Admin.
  const LANDED = { loading: 0.9, membrane_lot: 'ML-BAD' };
  const mistake = () => { start(); name(S2); G.sbChange(); G.put('loading', '0.9'); G.put('membrane_lot', 'ML-BAD'); return run(); };
  const store = change => { G.set({ runs: RUNS(STAMP(change)) }); G.sbSync(); };
  mistake(); G.put('loading', '0.3'); over(true); store(LANDED);
  eq('put right in the table, then its run is stored: it stays right, and is what the next sends', [G.has('loading'), run().loading], ['0.3', '0.3']);
  mistake(); G.put('loading', '0.3'); store(LANDED); over(true); store(LANDED);
  eq('…also where the store is read before the page hears of it', [G.has('loading'), run().loading], ['0.3', '0.3']);
  mistake(); over(true); store(LANDED); G.put('loading', '0.3'); store(LANDED);
  eq('…put right once it is stored', [run().loading, G.has('loading')], ['0.3', '0.3']);
  mistake(); G.put('loading', '0.3'); over(true);
  eq('…with the store read only by the next Run', [run(RUNS(STAMP(LANDED))).loading, G.has('loading')], ['0.3', '0.3']);
  mistake(); G.put('loading', '0.3'); run(); over(true, 1); store(LANDED);
  eq('…sent again before the first is stored', [G.has('loading'), run().loading], ['0.3', '0.3']);
  mistake(); G.put('loading', '0.3'); run(); store(LANDED);
  eq('……the store read before the page hears of it', [G.has('loading'), run().loading], ['0.3', '0.3']);
  mistake(); over(true); store(LANDED); store(Object.assign({}, LANDED, { membrane_lot: 'ML-RIGHT' }));
  eq('put right in Admin once it is stored: taken, and sent', [G.has('membrane_lot'), run().membrane_lot], ['ML-RIGHT', 'ML-RIGHT']);
  mistake(); over(true); store(Object.assign({}, LANDED, { membrane_lot: 'ML-RIGHT' })); store(LANDED);
  eq('…and put back there: taken again', G.has('membrane_lot'), 'ML-BAD');
  mistake(); over(true);
  eq('…the store read only by the next Run: sent, and shown', [run(RUNS(STAMP(Object.assign({}, LANDED, { membrane_lot: 'ML-RIGHT' })))).membrane_lot, G.has('membrane_lot')], ['ML-RIGHT', 'ML-RIGHT']);
  mistake(); store(Object.assign({}, LANDED, { membrane_lot: 'ML-RIGHT' })); over(true);
  eq('…or put back, by the next Run', [run(RUNS(STAMP(LANDED))).membrane_lot, G.has('membrane_lot')], ['ML-BAD', 'ML-BAD']);
  mistake(); store({ anode_lot: 'GL-EDIT' });
  eq('something else edited before it is stored: what was sent stays', [G.has('loading'), G.has('membrane_lot'), G.has('anode_lot')], ['0.9', 'ML-BAD', 'GL-EDIT']);
  mistake();
  const began = G.tick();
  over(true); G.set({ runs: RUNS(), began }); G.sbSync();
  eq('a list read before it was, and only back after: not taken for the store since', [G.has('loading'), G.has('membrane_lot')], ['0.9', 'ML-BAD']);
  store(LANDED);
  eq('…the next one is', [G.has('loading'), G.get().put.seen.membrane_lot], ['0.9', 'ML-BAD']);
  mistake(); over(false); store({ membrane_lot: 'ML-THEIRS', anode_lot: 'GL-EDIT' });
  eq('its run failed: what it sent is by hand still, and the next sends it', [G.has('membrane_lot'), G.has('anode_lot'), run().membrane_lot], ['ML-BAD', 'GL-EDIT', 'ML-BAD']);
  start(); name(S2); G.sbChange();
  const tape = () => [G.has('anode_layer'), G.has('anode_tape'), G.has('anode_tape_lot'), G.el('param-anode_tape').closest('.sb-cell').hidden];
  G.sbSetLayer('anode', 'GDE'); run(); G.sbSetLayer('anode', 'GDL'); over(true); store({ anode_layer: 'GDE', anode_tape: null, anode_tape_lot: null });
  eq('a layer sent by mistake, then put right: its tape is there again, stays, and is sent', [tape(), run().anode_tape], [['GDL', 'CT-03', 'CTL-07', false], 'CT-03']);
  mistake(); G.sbKeep(); G.sbChange();
  const again = [G.has('loading'), run().loading];
  over(true, 1); store(LANDED);
  eq('a mistake sent, kept as stored and changed again: the one stored after isn\'t taken for news', [again, G.has('loading'), G.has('membrane_lot')], [['0.3', '0.3'], '0.3', 'ML-04']);
  over(true); store({});
  eq('…and once both are over, as stored', [G.has('loading'), G.has('membrane_lot'), run().membrane_lot], ['0.3', 'ML-04', 'ML-04']);
  mistake(); G.sbRunOver('another', true); G.sbRunOver(undefined, true); store({});
  eq('another sample\'s run over: none of the table\'s', [G.get().put.out.length, G.has('loading')], [1, '0.9']);
  over(false); over(true); store({});
  eq('one over stays as it ended', [G.get().put.out.length, G.has('loading'), run().loading], [0, '0.9', '0.9']);
  start(); name(S2); G.sbChange();
  G.set({ going: { name: S2 }, runs: RUNS(STAMP({ loading: 0.35, anode_lot: 'GL-LATER' })) }); G.sbSync();
  const still = [G.has('loading'), G.has('anode_lot')];
  G.set({ going: { name: S2, sent: [] } }); G.sbSync();
  eq('while Run reads the store the table stays as it was clicked on; from then on it follows', [still, [G.has('loading'), G.has('anode_lot')]], [['0.3', 'GL-12'], ['0.35', 'GL-LATER']]);
  G.set({ going: null });
  start(); name(S2); G.sbChange();
  const took = run(RUNS(STAMP({ membrane_lot: 'ML-05', loading: 0.35 })));
  G.sbSync();
  eq('Run takes a lot stored since, and shows it, also as the section is drawn again from the list it overtook; the loading in sight is the run\'s', [took.membrane_lot, took.loading, G.has('membrane_lot'), G.has('loading')], ['ML-05', '0.3', 'ML-05', '0.3']);
  G.sbReset();
  eq('the table back to its defaults: it follows no sample', G.get().put, null);
  start();
  name(S1); G.sbChange();
  G.put('anode_lot', 'GL-99');
  G.set({ runs: RUNS({ [S1]: null }) }); G.sbSync();
  eq('its build emptied since: the table too, but for what was typed; its layers, which nothing says otherwise, as they were', ['membrane', 'membrane_lot', 'anode_type', 'anode_lot', 'cathode_type', 'cathode_layer'].map(k => G.has(k)), ['', '', '', 'GL-99', '', 'GDL']);
  G.set({ runs: RUNS({ [S1]: edited(B1, { cathode_layer: 'GDE', cathode_tape: null }) }) }); G.sbSync();
  eq('…and as stored once it is again', [G.has('cathode_layer'), G.has('cathode_type'), G.has('anode_lot')], ['GDE', 'GDL-C230', 'GL-99']);
  // A side the store has nothing of, with a run of the table's own out.
  const few = edited(B2, { anode_layer: 'GDE', anode_lot: null, anode_tape: null, anode_tape_lot: null, anode_loading: null });
  start({ [S2]: few }); name(S2); G.sbChange(); G.put('anode_loading', '0.3'); run();
  G.set({ runs: RUNS({ [S2]: edited(few, { anode_layer: null, anode_type: null }) }) }); G.sbSync();
  eq('all it had there taken out in Admin, a run out with more: the layer stays that run\'s, and goes with the next', [G.has('anode_type'), (r => [r.anode_layer, r.anode_loading])(run())], ['', ['GDE', '0.3']]);
  start(); name(S4); G.sbChange(); G.sbSetLayer('anode', 'GDE'); G.put('anode_type', 'GDE-MINE'); run();
  G.set({ runs: RUNS({ [S4]: edited(OLD, { anode_layer: 'GDL', anode_type: 'GDL-THEIRS' }) }) }); G.sbSync();
  eq('…stored there since for the first time, on the form\'s first layer: taken, layer and all', [G.has('anode_layer'), G.has('anode_type')], ['GDL', 'GDL-THEIRS']);
  start(); name(S4); G.sbChange(); G.set({ runs: RUNS({ [S4]: edited(OLD, { anode_layer: 'GDE', anode_type: 'GDE-THEIRS' }) }) }); G.sbSync();
  eq('…with none out, on the other', [G.has('anode_layer'), G.has('anode_type')], ['GDE', 'GDE-THEIRS']);
  start();
  name(S2); G.sbChange();
  G.set({ runs: RUNS().filter(e => e.sample_name !== S2) }); G.sbSync();
  eq('renamed or unlisted since: the table as it stands', [G.has('membrane'), G.has('membrane_lot')], ['BM-15R', 'ML-04']);
  start({ [S4]: OLD });
  name(S4); G.sbChange();
  G.set({ runs: RUNS({ [S4]: edited(OLD, { loading: 0.3, membrane: 'BM-13' }) }) }); G.sbSync();
  eq('a loading stored since where there was none: the box\'s, the user\'s, stays', [G.has('loading'), G.has('membrane')], ['0.4', 'BM-13']);
  start(); name(S4); G.put('loading', '0.27');
  eq('…and folded, the one in sight is the run\'s, whatever the store holds by then', [run(RUNS({ [S4]: edited(OLD, { loading: 0.3 }) })).loading, look()[1]], ['0.27', 'loading']);

  // ── a fill, and its Undo ──
  const SETTINGS = (n, k) => ({ key: k, name: n, fields: {}, runs: [], last: {}, by: [], claims: [], people: {} });
  start();
  name(S2); G.sbChange();
  G.put('cathode_lot', 'GE-77');
  G.set({ before: G.sbSnapshot() });                                  // the name field entered, and a search typed in it
  name('2612');
  G.lkFill(SETTINGS(S1, 'KS1'), { before: S2, typed: '2612' });
  eq('filled from another: its build, folded under its name', [G.has('sample_name'), look()[1], G.has('membrane_lot'), G.get().put.name], [S1, 'folded', 'ML-02', S1]);
  G.set({ runs: RUNS(STAMP({ membrane_lot: 'ML-05' })) });
  G.sbSync();
  eq('…which an edit of the sample before doesn\'t touch', G.has('membrane_lot'), 'ML-02');
  G.lkUndo();
  eq('Undo opens the build Change had open, as stored now, with what was typed', [G.has('sample_name'), look()[1], G.has('membrane_lot'), G.has('cathode_lot'), sends().membrane_lot], [S2, 'whole', 'ML-05', 'GE-77', 'ML-05']);
  start();
  G.lkFill(SETTINGS(S2, 'KS2'), { before: '', typed: '' });
  G.set({ runs: RUNS(STAMP({ membrane_lot: 'ML-05' })) }); G.sbSync();
  name(NEW);
  eq('a filled build edited since, then given another name: it goes along as edited', [G.has('membrane_lot'), look()[1], G.get().loaded], ['ML-05', 'whole', NEW]);
  G.set({ runs: RUNS(STAMP({ membrane_lot: 'ML-06' })) }); G.sbSync();
  eq('…and is then that name\'s: it follows no more', G.has('membrane_lot'), 'ML-05');
  name(S1);
  eq('…nor takes a stored sample\'s it is given to', G.has('membrane_lot'), 'ML-05');
  G.renderParams();
  eq('another form: nothing to follow', G.get().put, null);

  // ── Multi-Sample, settings per sample ──
  start();
  const params = b => Object.assign(Object.fromEntries(FC.map(f => [f.key, ''])), Object.fromEntries(Object.entries(b).map(([k, v]) => [k, String(v)])));
  G.set({ mode: 'multi', shared: false, at: 0, rows: [{ sampleName: S2, params: params(B2) }, { sampleName: S1, params: params(B1) }, { sampleName: S4, params: params(OLD) }] });
  G.put('sample_name', S1); G.set({ at: 1 }); G.sbChange();
  G.get().rows[1].params = G.collectParams();
  G.put('sample_name', S2); G.set({ at: 0 }); G.sbChange();
  G.put('anode_type', 'GDL-X');
  G.set({ runs: RUNS({ [S2]: edited(B2, { membrane_lot: 'ML-05', anode_type: 'GDL-Y' }), [S1]: edited(B1, { membrane_lot: 'ML-03' }), [S4]: edited(OLD, { membrane: 'BM-13' }) }) });
  G.sbSync();
  eq('each row Change has open follows its own sample, the one shown in the form', [G.has('membrane_lot'), G.has('anode_type')], ['ML-05', 'GDL-X']);
  eq('…another in its settings, and none that is kept as stored', [G.get().rows[1].params.membrane_lot, G.get().rows[2].params.membrane], ['ML-03', 'BM-12']);

  // ── a build in the form's fields ──
  start({}, 'Electrolyzer Pol Curve');
  G.put('loading', '0.5');
  G.sbSetValues(EL);
  eq('an electrolyzer\'s cathode loading is emptied with the rest: not the sample\'s before', [G.has('loading'), G.has('anode_layer')], ['', 'PTL']);
  start();
  G.put('loading', '0.5');
  G.sbSetValues(OLD);
  eq('a fuel cell\'s, an analysis setting, stays; a layer not stored is the form\'s first', [G.has('loading'), G.has('anode_layer'), G.has('cathode_layer')], ['0.5', 'GDL', 'GDE']);

  // ══ Admin › Cell build ══
  const SAMPLES = () => RUNS().map(e => ({ key: 'K' + e.sample_name, sample_name: e.sample_name, stand: e.stand, run_date: e.run_date, family: e.sample_name === E1 ? 'elx' : 'fc', build: e.build || null }));
  const K = n => 'K' + n;
  const open = () => { G = load(page); G.set({ samples: SAMPLES(), answer: { samples: [], total: 0, same: 0, lone: [], builds: {} } }); G.admPaneBuild(); };
  const list = () => G.doc.querySelectorAll('#admCbList .adm-pickrow').map(r => r.querySelector('.nm').textContent);
  const box = key => G.el('admcb-' + key);
  const btn = key => G.doc.querySelectorAll('#admCbForm .adm-cb-x').find(b => b.dataset.key === key);
  const pressed = side => box(side + '_layer').nextElementSibling.querySelectorAll('button').filter(b => b.getAttribute('aria-pressed') === 'true').map(b => b.dataset.v);
  const type = (key, v, bad) => { const el = box(key); el.value = bad ? '' : v; el.validity = { badInput: !!bad }; G.fire(el, 'input'); };
  open();
  eq('a kind\'s samples, and nothing to edit until one is ticked', [list(), plain(G.el('admCbForm')), plain(G.el('admCbFam'))], [[S1, S2, S4, S5], 'Tick the samples whose build to add or edit.', 'Fuel cell 4Electrolyzer 1']);
  G.admPickToggle('admCbList', K(S2));
  eq('one ticked: its build in the table, its layers pressed', [box('membrane').value, box('anode_loading').value, pressed('anode'), pressed('cathode'), box('cathode_tape').closest('.sb-cell').hidden],
     ['BM-15R', '0.1', ['GDL'], ['GDE'], true]);
  eq('…whose, and from what', plain(G.el('admCbHead')), `${S2}from its FC Durability run of 18 Dec 2026`);
  eq('…no box a run would collect', G.doc.querySelectorAll('#admBody [data-param]').length, 0);
  eq('…no "Empty on all" for one', G.doc.querySelectorAll('#admCbForm .adm-cb-x').filter(b => !b.hidden).length, 0);
  G.admPickToggle('admCbList', K(S1));
  const varies = ['membrane_lot', 'cathode_type', 'cathode_lot'];
  eq('two: "Varies" and "Empty on all" where they differ, and only there', [
    ['membrane'].concat(varies).map(k => [box(k).value, box(k).placeholder]), G.doc.querySelectorAll('#admCbForm .adm-cb-x').filter(b => !b.hidden).map(b => b.dataset.key), pressed('cathode'),
    G.doc.querySelectorAll('.adm-cb-say').map(plain)],
     [[['BM-15R', 'Type or pick'], ['', 'Varies'], ['', 'Varies'], ['', 'Varies']], varies, [], ['', 'varies']]);
  type('membrane_lot', 'ML-09');
  eq('one typed: outlined, its button gone', [box('membrane_lot').closest('.sb-cell').classList.contains('adm-cb-set'), box('membrane').closest('.sb-cell').classList.contains('adm-cb-set'), btn('membrane_lot').hidden], [true, false, true]);
  G.admCbEmpty('cathode_lot');
  eq('one emptied on both: said in its box, the button now keeps each one\'s', [box('cathode_lot').placeholder, plain(btn('cathode_lot')), btn('cathode_lot').hidden, G.get().st.set], ['Emptied on all of them', 'Keep each one’s', false, { membrane_lot: 'ML-09', cathode_lot: '' }]);
  type('anode_loading', '', true);
  G.admCbLayer('anode', 'GDE');
  eq('a number half typed is left as it stands while the rest is drawn again', [box('anode_loading').value, G.get().st.bad, pressed('anode'), box('anode_tape').closest('.sb-cell').hidden], ['', 'anode_loading', ['GDE'], true]);
  type('anode_loading', '0.2');
  G.admPickToggle('admCbList', K(S2));
  eq('one unticked: what was typed stays for the other', [G.get().st.set, box('membrane_lot').value, plain(G.el('admCbHead')).startsWith(S1)], [{ membrane_lot: 'ML-09', cathode_lot: '', anode_layer: 'GDE', anode_loading: '0.2' }, 'ML-09', true]);
  G.admPickToggle('admCbList', K(S1));
  eq('none ticked: it is let go, and the table with it', [G.get().st.set, G.get().st.bad, plain(G.el('admCbForm'))], [{}, '', 'Tick the samples whose build to add or edit.']);
  G.admPickToggle('admCbList', K(S5));
  eq('one with none stored: no layer pressed for it, and said', [pressed('anode'), pressed('cathode'), G.doc.querySelectorAll('.adm-cb-say').map(plain), plain(G.el('admCbHead'))], [[], [], ['none stored', 'none stored'], `${S5}no build stored yet`]);
  type('membrane', 'BM-12');
  G.admCbFamily('elx');
  eq('the other kind: its samples, nothing ticked, nothing typed', [list(), G.get().st.set, G.get().st.fields.find(f => f.key === 'anode_layer').options.map(o => o.value), plain(G.el('admCbForm'))],
     [[E1], {}, ['PTL', 'PTE'], 'Tick the samples whose build to add or edit.']);
  G.admPickToggle('admCbList', K(E1));
  eq('…with a cathode loading of its own to edit, and no note that it isn\'t', [box('loading').tagName, plain(G.el('admCbForm')).includes('isn’t edited here')], ['INPUT', false]);
  open();
  G.admPickToggle('admCbList', K(S2));
  eq('a fuel cell\'s isn\'t: text, and why', [box('loading').tagName, plain(G.el('admCbForm')).includes('isn’t edited here: run the sample again with Change')], ['DIV', true]);
  G.admPickStand('admCbList', 'none');
  eq('the filter: those with none stored', list(), [S5]);
  G.admPaneBuild();
  eq('…kept when the pane is drawn again, after a save', list(), [S5]);
  G.admPickStand('admCbList', 'some');
  eq('…those with one', list(), [S1, S2, S4]);

  // Opened on a sample, from its details (admBuildOpen).
  open();
  G.set({ cb: { fam: 'fc', q: 'zz', has: 'none' }, want: { key: K(E1), from: 2 } }); G.admPaneBuild();
  eq('opened on a sample: its kind, ticked, its build in the table, and nothing filtering the list', [list(), G.doc.querySelectorAll('#admCbList .adm-pickrow.on').map(r => plain(r.querySelector('.nm'))), plain(G.el('admCbHead')).startsWith(E1), G.get().cb],
     [[E1], [E1], true, { fam: 'elx', q: '', has: '' }]);
  eq('…its list scrolled to it, 60 px under the top', G.doc.querySelector('#admCbList .adm-pickrow.on').parentElement.scrollTop, -60);
  G.admPaneBuild();
  eq('…once: drawn again, nothing is ticked', G.doc.querySelectorAll('#admCbList .adm-pickrow.on').length, 0);
  G.set({ cb: { fam: 'fc', q: '', has: 'none' }, want: { key: 'gone', from: 2 } }); G.admPaneBuild();
  eq('…of one Admin doesn\'t list, the tab as it was', [list(), G.doc.querySelectorAll('#admCbList .adm-pickrow.on').length], [[S5], 0]);

  // The list as it is ticked, and as a build stored since changes it.
  open();
  G.doc.querySelector('.adm-picklist').scrollTop = 140;
  G.admPickToggle('admCbList', K(S4));
  const at = () => [G.doc.querySelector('.adm-picklist').scrollTop, (G.doc.activeElement || { dataset: {} }).dataset.key, G.doc.root.contains(G.doc.activeElement)];
  eq('ticked: the list where it was, the focus on that box', at(), [140, K(S4), true]);
  G.set({ answer: { samples: [], total: 0, same: 0, lone: [], builds: { [K(S4)]: { at: '2026-12-21T10:00:00Z', admin: true, values: { membrane: 'BM-NEW' } } } } });
  G.admCbPreview(); await G.settle();
  eq('…also when its build has changed since the list was read', [at(), box('membrane').value, G.doc.querySelectorAll('.adm-pickrow').map(r => plain(r.querySelector('.last')))[2]], [[140, K(S4), true], 'BM-NEW', 'BM-NEW']);
  const search = () => G.doc.querySelector('.adm-picksearch');
  search().setSelectionRange = () => {};
  search().selectionStart = 2;
  search().focus();
  G.set({ answer: { samples: [], total: 0, same: 0, lone: [], builds: { [K(S4)]: { at: '2026-12-21T10:30:00Z', admin: true, values: { membrane: 'BM-NEW2' } } } } });
  const caret = [];
  El.prototype.setSelectionRange = function (a, b) { caret.push(a, b); };
  G.admCbPreview(); await G.settle();
  delete El.prototype.setSelectionRange;
  eq('…the focus in the search left there, where it was typing', [G.doc.activeElement === search(), caret], [true, [2, 2]]);
  box('membrane').focus();
  G.set({ answer: { samples: [], total: 0, same: 0, lone: [], builds: { [K(S4)]: { at: '2026-12-21T11:00:00Z', admin: true, values: { membrane: 'BM-NEWER' } } } } });
  G.admCbPreview(); await G.settle();
  eq('…the focus in the table left there', [G.doc.activeElement.dataset.cb, G.doc.root.contains(G.doc.activeElement)], ['membrane', true]);
}

/* Breaks of the page these checks must catch: [what, the text, what it becomes, the text it comes after]. */
const MUTANTS = [
  ['a loading used but not shown, folded', '    table(false, without);\n', '    table(false, false);\n'],
  ['…or in a batch', 'table(!split.keep.length || split.get.length > 0, without.length > 0);', 'table(!split.keep.length || split.get.length > 0, false);'],
  ['…or not said', "[['Loading', 'None stored, so this run uses the one below']]", '[]'],
  ['…or in a batch not said', "const text = [sbSharedText(split), sbLoadingText(without)].filter(Boolean).join(' ');", 'const text = sbSharedText(split);'],
  ['the whole table under a folded build', "body.classList.toggle('sb-loading-only', !whole && loading);", ''],
  ['the loading alone once Change opened the table', "body.classList.toggle('sb-loading-only', !whole && loading);", "if (!whole && loading) body.classList.add('sb-loading-only');"],
  ['an electrolyzer\'s taken for a fuel cell\'s', "  if (sbLoadingEntered(fields) || !sbBuildFields", '  if (!sbBuildFields'],
  ['a loading stored passed over', 'return !b || b.values.loading === undefined; });', 'return true; });'],
  ['the table not following the store', "    if (SB_PUT && SB_PUT.name === name && !reading) SB_PUT = sbFollow(SB_PUT, _viewRuns, _viewBegan, sbFormTexts(), sbPutText);\n", ''],
  ['…while Run reads it too', 'SB_PUT.name === name && !reading)', 'SB_PUT.name === name)'],
  ['…nor once Run has', 'const reading = submitting && !(SB_RUN && SB_RUN.sent);', 'const reading = submitting;'],
  ['…following an earlier read back', 'stored = put && asOf >= put.asOf && sbStoredNow', 'stored = put && sbStoredNow'],
  ['a table being filled in folded under the user', '!cur.open && !sbFilling(cur);', '!cur.open;'],
  ['…with nothing typed kept open', '(SB_TOUCHED.size > 0 || (!!body', '(true || (!!body'],
  ['…folded with the focus in it', '|| (!!body && body.contains(document.activeElement))', ''],
  ['…any sample\'s kept open', '&& SB_FILLING === cur.name\n', '\n'],
  ['…one stored all along kept open, as it was named before the store was read', '(_viewLoaded || SB_FILLING === cur.name) ? cur.name : null;', 'true ? cur.name : null;'],
  ['…folded all the same as the store is read again', '(_viewLoaded || SB_FILLING === cur.name) ? cur.name : null;', '_viewLoaded ? cur.name : null;'],
  ['…one folded kept open from then on', 'SB_FILLING = !folded && !cur.open && ', 'SB_FILLING = !cur.open && '],
  ['…Keep as stored doing nothing to it', '  SB_FILLING = null;\n  sbSync();\n  const change', '  sbSync();\n  const change'],
  ['…for what was typed on another form', '  SB_TOUCHED = new Set();\n  wireSampleNameField();', '  wireSampleNameField();'],
  ['…sent as kept', 'opened || (!!filling && !shared))', 'opened)'],
  ['what a lost run had given to whatever sample is named', 'run.script !== lkScript() || run.name !== cur.name || ', 'run.script !== lkScript() || '],
  ['…on whatever form', 'run.script !== lkScript() || run.name', 'run.name'],
  ['…over what was entered since', 'if (SB_LOADED || SB_TOUCHED.size || sbStoredOf', 'if (SB_LOADED || sbStoredOf', "function sbGiveBack(run) {"],
  ['…to a sample stored since', ' || sbStoredOf(run.name, _viewRuns)) return;', ') return;', "function sbGiveBack(run) {"],
  ['…and kept for the next sample', '  SB_LOADED = run.name;\n', ''],
  ['…following under any name', 'if (SB_PUT && SB_PUT.name === name && ', 'if (SB_PUT && '],
  ['…taking what was changed by hand', 'if (sbSame(f, texts[k], base[k]) && ', 'if ('],
  ['…not when the build is emptied', "return sbStoredOf(name, runs) || ((runs || []).some(", "return sbStoredOf(name, runs) || ([].some("],
  ['…emptied when the sample is gone', "=== sbText(name)) ? { values: {} } : null);", "=== sbText(name)) ? { values: {} } : { values: {} });"],
  ['…taking its own run for news', 'if (own || !(k in now)) return;', 'if (!(k in now)) return;'],
  ['…a layer the store has nothing of put back to the form\'s first', "if (f.type === 'select' && sbText((values || {})[f.key]) === '') delete out[f.key];", ''],
  ['…a table opened with none for it', 'const seen = sbTexts(stored.values, lkFormFields(lkScript()));', 'const seen = sbTold(stored.values, lkFormFields(lkScript()));'],
  ['…not told that a run is over', '  if (run && !run.over) run.over = { stored, at: viewTick() };\n', ''],
  ['…told twice', 'if (run && !run.over) run.over', 'if (run) run.over'],
  ['…a run that failed taken for stored', 'run.over = { stored, at: viewTick() }', 'run.over = { stored: true, at: viewTick() }'],
  ['…or a stored one for failed', 'run.over = { stored, at: viewTick() }', 'run.over = { stored: false, at: viewTick() }'],
  ['…a run over not gone by', 'sbFollowed(texts, sbPutOver(put, asOf), stored,', 'sbFollowed(texts, put, stored,'],
  ['…nor by the next Run', 'sbFollowed(params, sbPutOver(put, read.at), now,', 'sbFollowed(params, put, now,'],
  ['…a list read before its run was stored taken for the store since', 'sbFollowed(texts, sbPutOver(put, asOf), stored,', 'sbFollowed(texts, sbPutOver(put, Infinity), stored,'],
  ['…the store of before kept by it', '  return Object.assign(r.put, { asOf });\n', '  return put;\n'],
  ['…a build put there never kept', "    SB_PUT = put;\n", ''],
  ['…a fill\'s', '  SB_PUT = build ? sbPutAs(settings.name, build) : null;\n', '  SB_PUT = null;\n'],
  ['…not after Undo', "  SB_PUT = f.prev.put || null;\n", ''],
  ['…nor from the search it began with', '    prev.put = SB_BEFORE.put;\n', ''],
  ['…a table put back to its defaults still', "  SB_LOADED = '';\n  SB_PUT = null;\n  sbBuildFields", "  SB_LOADED = '';\n  sbBuildFields"],
  ['…on another form still', "  SB_LOADED = '';\n  SB_PUT = null;\n  SB_TOUCHED", "  SB_LOADED = '';\n  SB_TOUCHED"],
  ['…a row not shown', "(k, v) => { row.params[k] = v; }", '() => {}'],
  ['…a row shown, from its settings', "sbFollow(row.sbOpen.put, _viewRuns, _viewBegan, here ? sbFormTexts() : row.params,", 'sbFollow(row.sbOpen.put, _viewRuns, _viewBegan, row.params,'],
  ['the store not read again by Change', "  // The list may have been read a while ago: read again, what was stored since comes into the table (sbFollow).\n  lkRuns();\n", ''],
  ['what it takes not marked filled', "if (text === '') lkUnmarkOne(el); else lkMark(el);", ''],
  ['the sides not drawn for the layer it takes', '  sbDrawSides();\n  const note = ', '  const note = '],
  ['an electrolyzer\'s loading left from the sample before', "    else if (f.key !== 'loading' || sbText(f.default) === '') out[f.key] = '';", "    else if (f.key !== 'loading') out[f.key] = '';"],
  ['a fuel cell\'s emptied', "    else if (f.key !== 'loading' || sbText(f.default) === '') out[f.key] = '';", "    else out[f.key] = '';"],
  ['the other kind keeping the ticks', "  admPickInit('admCbList', keys || []);\n  admPickRender('admCbList', admCbRows()", "  admPickRender('admCbList', admCbRows()"],
  ['opened on a sample, nothing ticked', "  admPickInit('admCbList', keys || []);", "  admPickInit('admCbList', []);"],
  ['…under the last filter', "  if (want) Object.assign(ADM_CB, { fam: want.family, q: '', has: '' });", '  if (want) Object.assign(ADM_CB, { fam: want.family });'],
  ['…of the kind last shown', "  if (want) Object.assign(ADM_CB, { fam: want.family, q: '', has: '' });", "  if (want) Object.assign(ADM_CB, { q: '', has: '' });"],
  ['…its list left at its top', "  if (on) on.parentElement.scrollTop = on.offsetTop - on.parentElement.offsetTop - 60;\n", ''],
  ['…each time it is drawn', "  ADM_CB_WANT = null;\n  if (want)", '  if (want)'],
  ['nothing ticked, and what was typed kept', "    Object.assign(st, { set: {}, bad: '' });\n    form.innerHTML", '    form.innerHTML'],
  ['a field that varies looking empty', "!b.same ? 'Varies' : ", "false ? 'Varies' : "],
  ['Empty on all offered where they agree', "  empty.hidden = b.same || value !== '';\n", '  empty.hidden = false;\n'],
  ['Empty on all never offered', "  empty.hidden = b.same || value !== '';\n", '  empty.hidden = true;\n'],
  ['its button always the same', "  empty.textContent = emptied ? 'Keep each one’s' : 'Empty on all';", "  empty.textContent = 'Empty on all';"],
  ['a changed box not outlined', "  cell.classList.toggle('adm-cb-set', f.key in st.set || st.bad === f.key);\n", ''],
  ['the boxes not filled as the ticks change', '    if (el.value !== value && f.key !== st.bad) el.value = value;\n', ''],
  ['a number half typed wiped', 'if (el.value !== value && f.key !== st.bad) el.value = value;', 'if (el.value !== value) el.value = value;'],
  ['the layers not drawn', '  sbDrawSides(SB_ADMIN);\n', ''],
  ['the filter reversed', "match: (r, v) => !v || (v === 'some') === !!r.build },", "match: (r, v) => !v || (v === 'none') === !!r.build },"],
  ['the filter forgotten after a save', '  list.dataset.stand = ADM_CB.has;\n', ''],
  ['the typing not heard', "  form.addEventListener('input', typed);\n", ''],
  ['the note on the cathode loading gone', "ADM_CB.fam === 'fc' ? `<p class=\"adm-note\">The cathode’s loading", "false ? `<p class=\"adm-note\">The cathode’s loading"],
  ['…or on an electrolyzer\'s', "ADM_CB.fam === 'fc' ? `<p class=\"adm-note\">The cathode’s loading", "true ? `<p class=\"adm-note\">The cathode’s loading"],
  ['the list back at its top after a tick', "  host.querySelector('.adm-picklist').scrollTop = top;\n", ''],
  ['the focus lost as the list is drawn again', '  if (box) box.focus({ preventScroll: true });\n', ''],
  ['…kept only for a tick', "was = key || (here ? on.dataset.key : '');", 'was = key;'],
  ['…taken from the table', "was = key || (here ? on.dataset.key : '');", "was = key || [...(ADM_PICKS[hostId] || [])][0];"],
  ['…the search\'s lost', '  if (caret !== null) {', '  if (false) {'],
  ['an Admin box a run would collect', "const SB_ADMIN = { id: 'admcb-', data: 'cb',", "const SB_ADMIN = { id: 'admcb-', data: 'param',"],
];

(async () => {
  await checks(PAGE);
  quiet = true;
  for (const [what, a, b, after] of MUTANTS) {
    const at = after ? PAGE.indexOf(after) : 0;
    const i = PAGE.indexOf(a, at);
    if (at < 0 || i < 0) { fail++; console.log('  FAIL mutant not applied: ' + what); continue; }
    failed = false;
    try {
      await checks(PAGE.slice(0, i) + b + PAGE.slice(i + a.length));
    } catch (e) {
      failed = true;
    }
    quiet = false;
    eq('mutant caught: ' + what, failed, true);
    quiet = true;
  }
  quiet = false;
  console.log(`${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
